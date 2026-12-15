"""Freeze a copy of ml_features so every model is scored on exactly the same rows (step 4 of docs/ml-roadmap.md).

What a freeze does, in order:
  1. reads the newest Delta VERSION of workspace.nba_v2_gold.ml_features and pins to it (VERSION AS OF n), so a daily build in the middle cannot change what is copied;
  2. writes workspace.nba_v2_gold.ml_dataset_<id>: every row of that version plus `block` (a number, see ml_folds.py), `block_label` (like '2023-24 H2') and `split` ('tune' or 'final_test').
     The table is created append-only (the database refuses edits and deletes), and the create FAILS if the table already exists: a frozen set is never overwritten;
  3. runs the gates below. Any failure stops here and nothing is recorded;
  4. records one row in ml_dataset_manifest (append-only): the source version, row count, a FINGERPRINT of every row, the first and last game, the git commit and the folds.

Why a copy and not only the version number: Databricks removes old table versions on its own clean-up schedule, so a version number alone can stop working.
The fingerprint is a sha-256 over every row's (person_id, game_id, _row_hash) in sorted order, so it does not depend on row order: the same rows always give the same fingerprint.

Run by hand (needs the Databricks CLI login and the warehouse id):  DATABRICKS_WAREHOUSE_ID=... .venv/bin/python scripts/ml_freeze.py v1
The SQL builders are pure text and are unit-tested; gates_for() is tested against corrupted copies in tests/test_ml_folds.py.
"""
import json
import os
import re
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import ml_folds as mf  # noqa: E402

SOURCE_TABLE = "workspace.nba_v2_gold.ml_features"
MANIFEST_TABLE = "workspace.nba_v2_gold.ml_dataset_manifest"
SPLITS = ("tune", "final_test")


def dataset_table(dataset_id: str) -> str:
    if not re.fullmatch(r"[a-z][a-z0-9_]{0,30}", dataset_id):
        raise ValueError("dataset id must be lowercase letters, digits and underscores, starting with a letter (for example v1)")
    return f"workspace.nba_v2_gold.ml_dataset_{dataset_id}"


def source_at(version: int) -> str:
    return f"{SOURCE_TABLE} VERSION AS OF {int(version)}"


def frozen_select(source: str) -> str:
    """The SELECT that makes the frozen rows from a source (a table at a version in production, a temp view in tests)."""
    return (f"SELECT *, CAST({mf.BLOCK_SQL} AS INT) AS block, {mf.LABEL_SQL} AS block_label, "
            f"CASE WHEN season <= {mf.TUNING_LAST_SEASON} THEN 'tune' ELSE 'final_test' END AS split FROM {source}")


def freeze_sql(dataset_id: str, version: int) -> str:
    """CREATE TABLE (no IF NOT EXISTS: an existing frozen set makes this fail, on purpose)."""
    return f"CREATE TABLE {dataset_table(dataset_id)} USING DELTA TBLPROPERTIES ('delta.appendOnly' = 'true') AS {frozen_select(source_at(version))}"


MANIFEST_DDL = (f"CREATE TABLE IF NOT EXISTS {MANIFEST_TABLE} (dataset_id STRING, created_at TIMESTAMP, source_table STRING, source_version BIGINT, "
                "row_count BIGINT, fingerprint STRING, first_game DATE, last_game DATE, tuning_last_season INT, git_commit STRING, folds STRING) "
                "USING DELTA TBLPROPERTIES ('delta.appendOnly' = 'true')")

# Same fingerprint on the frozen table and on the source version: order-independent.
FINGERPRINT_SQL = ("SELECT sha2(concat_ws('|', sort_array(collect_list(concat_ws(':', CAST(person_id AS STRING), game_id, _row_hash)))), 256) AS fp, "
                   "count(*) AS n, min(game_date) AS first_game, max(game_date) AS last_game FROM {T}")


def _fold_overlap_sql(f: mf.Fold) -> str:
    test = f"block >= {f.test_from}" + ("" if f.test_to is None else f" AND block <= {f.test_to}")
    return (f"SELECT count(*) AS bad FROM (SELECT max(CASE WHEN block <= {f.train_to} THEN game_date END) AS last_train, "
            f"min(CASE WHEN {test} THEN game_date END) AS first_test FROM {{T}}) WHERE last_train >= first_test")


def _fold_empty_sql(f: mf.Fold) -> str:
    test = f"block >= {f.test_from}" + ("" if f.test_to is None else f" AND block <= {f.test_to}")
    return f"SELECT CASE WHEN count(*) = 0 THEN 1 ELSE 0 END AS bad FROM {{T}} WHERE {test}"


def gates_for() -> dict[str, str]:
    """name -> SQL returning one number, the count of problems (0 = pass). {T} is the frozen table, {SRC} the source at the pinned version.
    Each gate recomputes its answer from the raw columns rather than trusting the stored block or split."""
    gates = {
        "row_count_differs_from_source": "SELECT CASE WHEN (SELECT count(*) FROM {T}) <> (SELECT count(*) FROM {SRC}) THEN 1 ELSE 0 END AS bad",
        "fingerprint_differs_from_source": ("SELECT CASE WHEN (SELECT sha2(concat_ws('|', sort_array(collect_list(concat_ws(':', CAST(person_id AS STRING), game_id, _row_hash)))), 256) FROM {T}) "
                                            "<> (SELECT sha2(concat_ws('|', sort_array(collect_list(concat_ws(':', CAST(person_id AS STRING), game_id, _row_hash)))), 256) FROM {SRC}) THEN 1 ELSE 0 END AS bad"),
        "key_not_unique": "SELECT count(*) AS bad FROM (SELECT person_id, game_id FROM {T} GROUP BY person_id, game_id HAVING count(*) > 1)",
        "block_missing_or_wrong": f"SELECT count(*) AS bad FROM {{T}} WHERE block IS NULL OR block <> {mf.BLOCK_SQL} OR block_label IS NULL OR block_label <> {mf.LABEL_SQL}",
        "split_missing_or_wrong": (f"SELECT count(*) AS bad FROM {{T}} WHERE split IS NULL OR split NOT IN {SPLITS} "
                                   f"OR split <> CASE WHEN season <= {mf.TUNING_LAST_SEASON} THEN 'tune' ELSE 'final_test' END "
                                   f"OR split <> CASE WHEN block < {mf.FIRST_FINAL_BLOCK} THEN 'tune' ELSE 'final_test' END"),
        "final_test_not_after_tuning": ("SELECT CASE WHEN (SELECT max(game_date) FROM {T} WHERE split = 'tune') >= (SELECT min(game_date) FROM {T} WHERE split = 'final_test') THEN 1 ELSE 0 END AS bad"),
    }
    for f in mf.ALL_FOLDS:
        gates[f"{f.name}_train_not_before_test"] = _fold_overlap_sql(f)
        gates[f"{f.name}_test_is_empty"] = _fold_empty_sql(f)
    return gates


def insert_manifest_sql(dataset_id: str, version: int, fingerprint: str, rows: int, first_game: str, last_game: str, commit: str) -> str:
    if not re.fullmatch(r"[0-9a-f]{64}", fingerprint) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", first_game) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", last_game):
        raise ValueError("fingerprint or dates are not in the expected form")
    commit = commit if re.fullmatch(r"[0-9a-f]{7,40}", commit) else "unknown"
    folds = mf.folds_json().replace("'", "''")
    return (f"INSERT INTO {MANIFEST_TABLE} VALUES ('{dataset_id}', current_timestamp(), '{SOURCE_TABLE}', {int(version)}, {int(rows)}, '{fingerprint}', "
            f"DATE'{first_game}', DATE'{last_game}', {mf.TUNING_LAST_SEASON}, '{commit}', '{folds}')")


# ---- running it against the warehouse (the only part that is not pure text)

def _sql(statement: str):
    warehouse = os.environ.get("DATABRICKS_WAREHOUSE_ID")
    if not warehouse:
        raise SystemExit("set DATABRICKS_WAREHOUSE_ID")
    body = {"warehouse_id": warehouse, "statement": statement, "wait_timeout": "50s"}
    out = subprocess.run(["databricks", "api", "post", "/api/2.0/sql/statements", "--json", json.dumps(body)], capture_output=True, text=True)
    r = json.loads(out.stdout)
    if r["status"]["state"] != "SUCCEEDED":
        raise RuntimeError(f"SQL failed: {r['status']}")
    return r.get("result", {}).get("data_array", [])


def freeze(dataset_id: str) -> int:
    table = dataset_table(dataset_id)
    try:
        _sql(f"DESCRIBE TABLE {table}")
        print(f"{table} already exists. A frozen set is never overwritten; choose a new id.")
        return 1
    except RuntimeError:
        pass  # does not exist: good
    version = int(_sql(f"DESCRIBE HISTORY {SOURCE_TABLE} LIMIT 1")[0][0])
    print(f"pinning {SOURCE_TABLE} at version {version}")
    _sql(freeze_sql(dataset_id, version))
    bad = {}
    for name, sql in gates_for().items():
        n = int(_sql(sql.format(T=table, SRC=source_at(version)))[0][0])
        if n:
            bad[name] = n
    if bad:
        print("GATES FAILED, nothing recorded; the table was created and needs a decision:", bad)
        return 1
    fp, n, first, last = _sql(FINGERPRINT_SQL.format(T=table))[0]
    commit = subprocess.run(["git", "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
    _sql(MANIFEST_DDL)
    _sql(insert_manifest_sql(dataset_id, version, fp, int(n), first, last, commit))
    print(f"frozen {table}: {n} rows, games {first} to {last}, fingerprint {fp[:16]}..., {len(gates_for())} gates pass, manifest row written")
    return 0


if __name__ == "__main__":
    sys.exit(freeze(sys.argv[1] if len(sys.argv) > 1 else "v1"))
