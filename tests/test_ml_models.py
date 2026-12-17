import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import ml_harness as h  # noqa: E402
import ml_metrics as mm  # noqa: E402
import ml_models as mo  # noqa: E402
from test_ml_harness import make_df  # noqa: E402


def with_context(df, seed=1, signal=0.0):
    rng = np.random.default_rng(seed)
    for c in mo.CONTEXT:
        df[c] = rng.normal(size=len(df))
    for st in mm.STATS:                                       # the rolling columns the quantile model reads
        for k in ("l5_mean", "l10_mean", "ew10", "season_mean"):
            df[f"{st}_{k}"] = df[f"baseline_{st}"] + rng.normal(0, 1, len(df))
        df[f"{st}_l10_std"] = np.abs(rng.normal(4, 1, len(df)))
    df["days_rest"] = df["days_rest"].where(rng.random(len(df)) > 0.1)        # some gaps, as in the real data
    df["label_pts"] = df["label_pts"] + signal * df["is_home"]
    return df


def test_predicts_every_row_with_a_range_and_no_gaps_even_when_inputs_are_missing():
    df = with_context(make_df())
    m = mo.RidgeMiss(10)
    m.fit(df[df["block"] < 3])
    p = m.predict(df[df["block"] == 4])
    assert len(p) == (df["block"] == 4).sum() and not p.isna().any().any()
    assert (p["hi_pts"] > p["lo_pts"]).all()


def test_it_learns_a_planted_effect_and_beats_the_baseline_on_it():
    df = with_context(make_df(per_block=80), signal=3.0)       # points are 3 higher per unit of is_home: baseline cannot know
    base = h.run_tuning(h.BaselineModel(), df).pooled
    ridge = h.run_tuning(mo.RidgeMiss(1.0), df).pooled
    assert mm.paired(base, ridge, "pts")["improvement"] > 0.1
    assert abs(mm.paired(base, ridge, "reb")["improvement"]) < 0.05    # no effect planted in rebounds: stays close to the baseline


def test_heavy_penalty_moves_predictions_less_than_a_light_one():
    df = with_context(make_df(per_block=80), signal=3.0)
    tr, te = df[df["block"] < 3], df[df["block"] == 4]
    shifts = []
    for a in (1.0, 1e6):
        m = mo.RidgeMiss(a)
        m.fit(tr)
        shifts.append((m.predict(te)["pred_pts"] - te["baseline_pts"]).std())   # spread of the shift: the average miss is not penalized
    assert shifts[1] < shifts[0] / 10


def test_final_test_stays_locked_for_it_and_runs_repeat():
    df = with_context(make_df())
    with pytest.raises(h.FinalTestLocked):
        h.run_final(mo.RidgeMiss(), df)
    a, b = h.run_tuning(mo.RidgeMiss(10), df).pooled, h.run_tuning(mo.RidgeMiss(10), df).pooled
    pd.testing.assert_frame_equal(a, b)


def test_quantile_range_covers_about_eighty_percent_where_the_baseline_range_does_not():
    rng = np.random.default_rng(5)
    df = with_context(make_df(per_block=80))
    for s in mm.STATS:                                    # results spread around the forecast by 6 units, but the baseline's own range claims +-4
        df[f"label_{s}"] = df[f"baseline_{s}"] + rng.normal(0, 6, len(df))
    qr = mo.QuantileRange(3, 0.1, 60)
    base = mm.mae_table(h.run_tuning(h.BaselineModel(), df).pooled).set_index(["group", "stat"])
    res = mm.mae_table(h.run_tuning(qr, df).pooled).set_index(["group", "stat"])
    assert base.loc[("all", "pts"), "coverage"] < 0.6
    assert 0.7 < res.loc[("all", "pts"), "coverage"] < 0.9


def test_quantile_range_keeps_the_baseline_point_forecast_and_an_ordered_range_and_stays_locked():
    df = with_context(make_df())
    qr = mo.QuantileRange(3, 0.1, 30)
    qr.fit(df[df["block"] < 3])
    te = df[df["block"] == 4]
    p = qr.predict(te)
    assert np.array_equal(p["pred_ast"].to_numpy(), te["baseline_ast"].astype(float).to_numpy())
    assert all((p[f"hi_{s}"] >= p[f"lo_{s}"]).all() for s in mm.STATS) and not p.isna().any().any()
    with pytest.raises(h.FinalTestLocked):
        h.run_final(qr, df)


def test_gbm_miss_finds_an_interaction_the_ridge_cannot_and_stays_sane():
    rng = np.random.default_rng(9)
    df = with_context(make_df(per_block=80))
    both = (df["is_home"] > 0) & (df["is_b2b"] > 0)           # an effect only when two conditions hold together: not a straight line
    df["is_b2b"] = rng.normal(size=len(df))
    both = (df["is_home"] > 0) & (df["is_b2b"] > 0)
    df["label_pts"] = df["baseline_pts"] + np.where(both, 8.0, 0.0) + rng.normal(0, 1, len(df))
    base = h.run_tuning(h.BaselineModel(), df).pooled
    gbm = h.run_tuning(mo.GbmMiss(3, 0.1, 80, min_leaf=10), df).pooled
    ridge = h.run_tuning(mo.RidgeMiss(1.0), df).pooled
    assert mm.paired(base, gbm, "pts")["improvement"] > mm.paired(base, ridge, "pts")["improvement"] + 0.1
    assert not gbm.isna().any().any()


def test_gbm_miss_is_locked_out_of_the_final_test_and_repeats():
    df = with_context(make_df(per_block=80))
    with pytest.raises(h.FinalTestLocked):
        h.run_final(mo.GbmMiss(), df)
    a, b = h.run_tuning(mo.GbmMiss(3, 0.1, 20), df).pooled, h.run_tuning(mo.GbmMiss(3, 0.1, 20), df).pooled
    pd.testing.assert_frame_equal(a, b)
