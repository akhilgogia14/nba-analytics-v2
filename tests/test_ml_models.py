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
