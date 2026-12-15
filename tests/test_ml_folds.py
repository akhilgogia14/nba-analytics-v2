import sys
from datetime import date, timedelta
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import ml_folds as mf  # noqa: E402
import ml_freeze as fz  # noqa: E402


# ---------- the fold rules (pure Python)

def test_block_numbers_and_edges():
    assert mf.block_index(2023, date(2022, 10, 18)) == 0     # first game in ml_features
    assert mf.block_index(2023, date(2022, 12, 31)) == 0     # last day of H1
    assert mf.block_index(2023, date(2023, 1, 1)) == 1       # first day of H2
    assert mf.block_index(2023, date(2023, 4, 9)) == 1
    assert mf.block_index(2024, date(2023, 10, 24)) == 2
    assert mf.block_index(2025, date(2025, 1, 1)) == 5
    assert mf.block_index(2026, date(2025, 10, 21)) == 6     # first final-test block
    assert mf.block_label(0) == "2022-23 H1" and mf.block_label(5) == "2024-25 H2" and mf.block_label(6) == "2025-26 H1" and mf.block_label(8) == "2026-27 H1"
    assert mf.FIRST_FINAL_BLOCK == 6


def test_five_tuning_folds_expand_and_look_only_forward():
    assert [f.name for f in mf.TUNING_FOLDS] == ["fold1", "fold2", "fold3", "fold4", "fold5"]
    for k, f in enumerate(mf.TUNING_FOLDS, start=1):
        assert (f.train_to, f.test_from, f.test_to) == (k - 1, k, k)      # trains on everything before its single test block
        assert f.train_to < f.test_from                                    # never on or after it
    assert [f.test_from for f in mf.TUNING_FOLDS] == [1, 2, 3, 4, 5]       # block 0 is training only


def test_each_tuning_block_is_tested_once_and_the_final_test_is_after_all_of_them():
    for b in range(1, 6):
        assert sum(f.tests_on(b) for f in mf.TUNING_FOLDS) == 1
    assert not any(f.tests_on(0) for f in mf.TUNING_FOLDS)
    ft = mf.FINAL_TEST
    assert ft.train_to == 5 and ft.test_from == 6 and ft.test_to is None
    assert all(not ft.tests_on(b) for b in range(0, 6)) and all(ft.tests_on(b) for b in (6, 7, 8, 20))  # open-ended: grows as games are played
    assert max(f.test_from for f in mf.TUNING_FOLDS) < ft.test_from


def test_the_final_test_never_trains_on_itself_and_tuning_never_touches_it():
    for f in mf.TUNING_FOLDS:
        assert not any(f.trains_on(b) or f.tests_on(b) for b in range(6, 12))
    assert not any(mf.FINAL_TEST.trains_on(b) for b in range(6, 12))


def test_rows_for_splits_without_shuffling():
    rows = [{"block": b, "i": i} for i, b in enumerate([0, 0, 1, 2, 3, 6])]
    train, test = mf.rows_for(mf.TUNING_FOLDS[2], rows)     # fold3: train 0-2, test 3
    assert [r["i"] for r in train] == [0, 1, 2, 3] and [r["i"] for r in test] == [4]
    train, test = mf.rows_for(mf.FINAL_TEST, rows)
    assert [r["i"] for r in train] == [0, 1, 2, 3, 4] and [r["i"] for r in test] == [5]


def test_split_of_and_folds_json():
    assert [mf.split_of(b) for b in (0, 5, 6, 9)] == ["tune", "tune", "final_test", "final_test"]
    assert '"fold1"' in mf.folds_json() and '"final_test"' in mf.folds_json()


# ---------- the SQL and the Python agree (local Spark)

def nba_days():
    out = []
    for season in range(2023, 2029):
        d = date(season - 1, 10, 1)
        while d <= date(season, 6, 30):
            out.append((season, d))
            d += timedelta(days=1)
    return out


def test_sql_block_and_label_agree_with_python_on_every_nba_day(spark):
    df = spark.createDataFrame(nba_days(), "season int, game_date date")
    df.createOrReplaceTempView("days")
    rows = spark.sql(f"SELECT season, game_date, CAST({mf.BLOCK_SQL} AS INT) AS b, {mf.LABEL_SQL} AS l FROM days").collect()
    assert len(rows) > 1500
    for r in rows:
        assert r.b == mf.block_index(r.season, r.game_date), r
        assert r.l == mf.block_label(r.b), r


# ---------- the frozen table's gates, and corrupted copies that must trip them

DATES = [date(2022, 10, 25), date(2022, 11, 30), date(2022, 12, 31), date(2023, 1, 1), date(2023, 2, 15), date(2023, 4, 10)]


def source_rows():
    rows, n = [], 0
    for season in range(2023, 2028):
        for d in DATES:
            for pid in (1, 2):
                n += 1
                gd = date(d.year + (season - 2023), d.month, d.day)
                rows.append((pid, f"g{n:04d}", gd, season, f"h{n:04d}"))
    return rows


@pytest.fixture()
def frozen(spark):
    spark.createDataFrame(source_rows(), "person_id long, game_id string, game_date date, season int, _row_hash string").createOrReplaceTempView("src")
    spark.sql(fz.frozen_select("src")).createOrReplaceTempView("frozen_clean")
    return spark


def run_gates(spark, table):
    return {name: spark.sql(sql.format(T=table, SRC="src")).collect()[0][0] for name, sql in fz.gates_for().items()}


def corrupt(spark, how):
    """A corrupted copy of the clean frozen table, as the view `bad`."""
    df = spark.table("frozen_clean")
    from pyspark.sql import functions as F
    if how == "drop_a_row":
        df = df.filter("game_id <> 'g0010'")
    elif how == "change_a_hash":
        df = df.withColumn("_row_hash", F.when(F.col("game_id") == "g0010", F.lit("tampered")).otherwise(F.col("_row_hash")))
    elif how == "duplicate_a_row":
        df = df.unionByName(df.filter("game_id = 'g0010'"))
    elif how == "wrong_block":      # a game in block 1 labelled block 0 (so a 'train' row sits inside fold1's test block dates)
        df = df.withColumn("block", F.when(F.col("game_id") == "g0007", F.lit(0)).otherwise(F.col("block")))
    elif how == "wrong_split":
        df = df.withColumn("split", F.when(F.col("game_id") == "g0001", F.lit("final_test")).otherwise(F.col("split")))
    elif how == "null_block":
        df = df.withColumn("block", F.when(F.col("game_id") == "g0001", F.lit(None).cast("int")).otherwise(F.col("block")))
    elif how == "wrong_label":
        df = df.withColumn("block_label", F.when(F.col("game_id") == "g0001", F.lit("2099-00 H9")).otherwise(F.col("block_label")))
    elif how == "empty_block_3":
        df = df.filter("block <> 3")
    elif how == "final_test_row_in_the_past":
        df = df.withColumn("split", F.when(F.col("game_id") == "g0001", F.lit("final_test")).otherwise(F.col("split"))) \
               .withColumn("block", F.when(F.col("game_id") == "g0001", F.lit(6)).otherwise(F.col("block")))
    df.createOrReplaceTempView("bad")
    return "bad"


def test_every_gate_passes_on_a_clean_frozen_table(frozen):
    res = run_gates(frozen, "frozen_clean")
    assert set(res) == set(fz.gates_for())
    assert all(v == 0 for v in res.values()), res
    assert len(res) == 6 + 2 * len(mf.ALL_FOLDS)


CASES = [
    ("drop_a_row", {"row_count_differs_from_source", "fingerprint_differs_from_source"}),
    ("change_a_hash", {"fingerprint_differs_from_source"}),
    ("duplicate_a_row", {"row_count_differs_from_source", "key_not_unique", "fingerprint_differs_from_source"}),
    ("wrong_block", {"block_missing_or_wrong", "fold1_train_not_before_test"}),
    ("wrong_split", {"split_missing_or_wrong"}),
    ("null_block", {"block_missing_or_wrong"}),
    ("wrong_label", {"block_missing_or_wrong"}),
    ("empty_block_3", {"fold3_test_is_empty", "row_count_differs_from_source"}),
    ("final_test_row_in_the_past", {"final_test_not_after_tuning", "split_missing_or_wrong", "block_missing_or_wrong"}),
]


@pytest.mark.parametrize("how,must_fire", CASES)
def test_corrupted_copies_trip_the_right_gates(frozen, how, must_fire):
    fired = {k for k, v in run_gates(frozen, corrupt(frozen, how)).items() if v}
    assert must_fire <= fired, (how, fired)


def test_every_fixed_gate_is_proven_to_fire_by_some_corrupted_copy():
    proven = set().union(*(names for _, names in CASES))
    fixed = {g for g in fz.gates_for() if not g.startswith(tuple(f.name for f in mf.ALL_FOLDS))}
    assert fixed <= proven, fixed - proven


def test_final_test_empty_gate_fires_when_there_are_no_final_rows(frozen):
    df = frozen.table("frozen_clean").filter("block < 6")
    df.createOrReplaceTempView("bad")
    assert run_gates(frozen, "bad")["final_test_test_is_empty"] == 1


# ---------- the fingerprint

def fp(spark, table):
    return spark.sql(fz.FINGERPRINT_SQL.format(T=table)).collect()[0]["fp"]


def test_fingerprint_is_stable_and_ignores_row_order(frozen):
    a = fp(frozen, "frozen_clean")
    assert a == fp(frozen, "frozen_clean")                                    # two runs, same answer
    frozen.table("frozen_clean").orderBy("game_id", ascending=False).repartition(3).createOrReplaceTempView("shuffled")
    assert fp(frozen, "shuffled") == a                                        # order does not matter
    assert len(a) == 64


def test_fingerprint_changes_when_any_row_changes(frozen):
    a = fp(frozen, "frozen_clean")
    for how in ("change_a_hash", "drop_a_row", "duplicate_a_row"):
        assert fp(frozen, corrupt(frozen, how)) != a, how


# ---------- the SQL text

def test_freeze_sql_pins_a_version_is_append_only_and_never_overwrites():
    sql = fz.freeze_sql("v1", 9)
    assert "VERSION AS OF 9" in sql and "ml_features" in sql
    assert "delta.appendOnly' = 'true'" in sql
    assert sql.startswith("CREATE TABLE workspace.nba_v2_gold.ml_dataset_v1 ")
    assert "IF NOT EXISTS" not in sql and "OR REPLACE" not in sql
    assert "AS block" in sql and "AS block_label" in sql and "AS split" in sql


def test_dataset_ids_are_checked():
    for bad in ("", "V1", "v 1", "v1; DROP TABLE x", "1v", "a" * 40):
        with pytest.raises(ValueError):
            fz.dataset_table(bad)
    assert fz.dataset_table("v1") == "workspace.nba_v2_gold.ml_dataset_v1"


def test_manifest_insert_is_checked_and_complete():
    sql = fz.insert_manifest_sql("v1", 9, "a" * 64, 108858, "2022-10-18", "2026-12-13", "abcdef1234567")
    assert sql.startswith("INSERT INTO workspace.nba_v2_gold.ml_dataset_manifest VALUES ('v1'") and "108858" in sql and "'abcdef1234567'" in sql
    assert "'unknown'" in fz.insert_manifest_sql("v1", 9, "a" * 64, 1, "2022-10-18", "2026-12-13", "not a commit")
    for fpv in ("short", "z" * 64, "a" * 64 + "'"):
        with pytest.raises(ValueError):
            fz.insert_manifest_sql("v1", 9, fpv, 1, "2022-10-18", "2026-12-13", "abc1234")
    with pytest.raises(ValueError):
        fz.insert_manifest_sql("v1", 9, "a" * 64, 1, "2022-10-18'; --", "2026-12-13", "abc1234")
    assert "append" in fz.MANIFEST_DDL.lower() and "appendOnly" in fz.MANIFEST_DDL
