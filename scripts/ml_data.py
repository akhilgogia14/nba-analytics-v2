"""Load a frozen dataset (step 4) for the model harness, and refuse to use it if it is not exactly what the manifest says.

load_dataset("v1") reads workspace.nba_v2_gold.ml_dataset_v1 through the SQL warehouse (Databricks CLI login, profile DEFAULT), checks the
row count and the fingerprint against the manifest row, and caches the rows in .cache/ml/ (git-ignored) under the fingerprint, so a rerun is
fast and a changed dataset can never be mistaken for the old one. The fingerprint is the same sha-256 as scripts/ml_freeze.py computes in SQL:
every row's person_id:game_id:_row_hash, sorted, joined with '|'.
Needs requirements-ml.txt and the warehouse id in DATABRICKS_WAREHOUSE_ID.
"""
import hashlib
import os
import re
from pathlib import Path

import pandas as pd

CACHE_DIR = Path(__file__).resolve().parent.parent / ".cache" / "ml"
MANIFEST_TABLE = "workspace.nba_v2_gold.ml_dataset_manifest"


def fingerprint(df: pd.DataFrame) -> str:
    """Order-independent sha-256 of the rows, equal to ml_freeze.FINGERPRINT_SQL on the same rows."""
    keys = sorted(f"{p}:{g}:{h}" for p, g, h in zip(df["person_id"], df["game_id"], df["_row_hash"]))
    return hashlib.sha256("|".join(keys).encode("utf-8")).hexdigest()


def _connect():
    from databricks import sql
    from databricks.sdk.core import Config
    warehouse = os.environ.get("DATABRICKS_WAREHOUSE_ID")
    if not warehouse:
        raise SystemExit("set DATABRICKS_WAREHOUSE_ID")
    cfg = Config(profile=os.environ.get("DATABRICKS_CONFIG_PROFILE", "DEFAULT"))
    return sql.connect(server_hostname=cfg.host.replace("https://", ""), http_path=f"/sql/1.0/warehouses/{warehouse}", credentials_provider=lambda: cfg.authenticate)


def manifest_row(conn, dataset_id: str) -> dict:
    if not re.fullmatch(r"[a-z][a-z0-9_]{0,30}", dataset_id):
        raise ValueError("bad dataset id")
    with conn.cursor() as cur:
        cur.execute(f"SELECT dataset_id, source_version, row_count, fingerprint, first_game, last_game, git_commit FROM {MANIFEST_TABLE} WHERE dataset_id = '{dataset_id}'")
        rows = cur.fetchall()
    if len(rows) != 1:
        raise RuntimeError(f"expected one manifest row for {dataset_id}, found {len(rows)}")
    r = rows[0]
    return {"dataset_id": r[0], "source_version": int(r[1]), "row_count": int(r[2]), "fingerprint": r[3], "first_game": str(r[4]), "last_game": str(r[5]), "git_commit": r[6]}


def verify(df: pd.DataFrame, manifest: dict) -> None:
    if len(df) != manifest["row_count"]:
        raise RuntimeError(f"{manifest['dataset_id']}: {len(df)} rows, manifest says {manifest['row_count']}")
    fp = fingerprint(df)
    if fp != manifest["fingerprint"]:
        raise RuntimeError(f"{manifest['dataset_id']}: fingerprint {fp[:16]} does not match the manifest {manifest['fingerprint'][:16]}")


def load_dataset(dataset_id: str = "v1") -> tuple[pd.DataFrame, dict]:
    """(rows, manifest). Raises if the rows are not exactly the frozen set."""
    conn = _connect()
    try:
        manifest = manifest_row(conn, dataset_id)
        cache = CACHE_DIR / f"{dataset_id}_{manifest['fingerprint'][:16]}.parquet"
        if cache.exists():
            df = pd.read_parquet(cache)
        else:
            with conn.cursor() as cur:
                cur.execute(f"SELECT * FROM workspace.nba_v2_gold.ml_dataset_{dataset_id} ORDER BY person_id, game_id")
                df = cur.fetchall_arrow().to_pandas()
            df["game_date"] = pd.to_datetime(df["game_date"])
        df["game_date"] = pd.to_datetime(df["game_date"])
        verify(df, manifest)
        if not cache.exists():
            CACHE_DIR.mkdir(parents=True, exist_ok=True)
            df.to_parquet(cache)
        return df, manifest
    finally:
        conn.close()
