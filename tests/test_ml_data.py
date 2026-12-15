import sys
from pathlib import Path

import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import ml_data as md  # noqa: E402
import ml_freeze as fz  # noqa: E402


def df():
    return pd.DataFrame({"person_id": [3, 1, 2, 1], "game_id": ["0022500002", "0022500001", "g9", "0022500002"], "_row_hash": ["bb", "aa", "cc", "dd"]})


def test_fingerprint_ignores_row_order_and_notices_any_change():
    a = md.fingerprint(df())
    assert a == md.fingerprint(df().iloc[::-1]) and len(a) == 64
    changed = df()
    changed.loc[2, "_row_hash"] = "cd"
    assert md.fingerprint(changed) != a
    assert md.fingerprint(df().iloc[:3]) != a


def test_the_pandas_fingerprint_equals_the_sql_one_used_when_freezing(spark):
    from datetime import date
    d = df()
    spark.createDataFrame([(*r, date(2026, 1, 1)) for r in d.itertuples(index=False, name=None)], "person_id long, game_id string, _row_hash string, game_date date").createOrReplaceTempView("t")
    sql_fp = spark.sql(fz.FINGERPRINT_SQL.format(T="t")).collect()[0]["fp"]
    assert md.fingerprint(df()) == sql_fp


def test_verify_refuses_a_dataset_that_is_not_the_frozen_one():
    d = df()
    good = {"dataset_id": "v1", "row_count": 4, "fingerprint": md.fingerprint(d)}
    md.verify(d, good)
    with pytest.raises(RuntimeError, match="rows"):
        md.verify(d.iloc[:3], good)
    with pytest.raises(RuntimeError, match="fingerprint"):
        md.verify(d, {**good, "fingerprint": "0" * 64})


def test_dataset_ids_are_checked_before_they_reach_sql():
    for bad in ("V1", "v1'; DROP TABLE x --", ""):
        with pytest.raises(ValueError):
            md.manifest_row(None, bad)
