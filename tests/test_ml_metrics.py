import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import ml_metrics as mm  # noqa: E402


def rows(n=4, **over):
    df = pd.DataFrame({
        "person_id": range(1, n + 1), "game_id": [f"g{i}" for i in range(n)], "game_date": pd.to_datetime(["2026-01-01"] * n),
        "season_label": ["2025-26"] * n, "block": [7] * n, "is_rotation": [True, True, False, False][:n], "minutes_l10_mean": [32.0, 22.0, 12.0, 5.0][:n],
        **{f"label_{s}": [10.0, 20.0, 30.0, 40.0][:n] for s in mm.STATS},
    })
    for k, v in over.items():
        df[k] = v
    return df


def preds(df, delta, **extra):
    out = pd.DataFrame(index=df.index)
    for s in mm.STATS:
        out[f"pred_{s}"] = df[f"label_{s}"] + np.asarray(delta, dtype=float)
    for k, v in extra.items():
        out[k] = v
    return out


def test_scored_gives_absolute_misses_and_rejects_bad_predictions():
    df = rows()
    sc = mm.scored(df, preds(df, [1, -2, 3, -4]))
    assert sc["err_pts"].tolist() == [1, 2, 3, 4]
    assert sc["actual_pts"].tolist() == [10, 20, 30, 40]
    with pytest.raises(ValueError, match="index"):
        mm.scored(df, preds(df, [0, 0, 0, 0]).iloc[::-1])
    bad = preds(df, [0, 0, 0, 0])
    bad.loc[2, "pred_ast"] = np.nan
    with pytest.raises(ValueError, match="missing"):
        mm.scored(df, bad)


def test_minutes_bands_use_the_contract_edges():
    s = pd.Series([0.0, 9.99, 10.0, 19.99, 20.0, 29.99, 30.0, 48.0])
    assert mm.band_of(s).tolist() == ["under 10", "under 10", "10 to 20", "10 to 20", "20 to 30", "20 to 30", "30 and up", "30 and up"]


def test_mae_table_is_hand_checkable():
    df = rows()
    sc = mm.scored(df, preds(df, [1, -2, 3, -4]))
    t = mm.mae_table(sc).set_index(["group", "stat"])
    assert t.loc[("all", "pts"), "mae"] == 2.5 and t.loc[("all", "pts"), "n"] == 4
    assert t.loc[("rotation", "pts"), "mae"] == 1.5 and t.loc[("rotation", "pts"), "n"] == 2      # rows 1 and 2: misses 1 and 2
    assert t.loc[("band: 30 and up", "pts"), "mae"] == 1 and t.loc[("band: under 10", "pts"), "mae"] == 4
    assert t.loc[("season: 2025-26", "pts"), "n"] == 4
    assert t.loc[("all", "pts"), "bias"] == (1 - 2 + 3 - 4) / 4
    assert "coverage" not in t.columns                                                          # no range given, none reported


def test_coverage_counts_results_inside_the_range_inclusive_and_width_is_the_mean():
    df = rows()                                   # results 10, 20, 30, 40
    p = preds(df, [0, 0, 0, 0])
    for s in mm.STATS:
        p[f"lo_{s}"] = df[f"label_{s}"] + np.array([-1.0, 0.0, -5.0, 2.0])
        p[f"hi_{s}"] = df[f"label_{s}"] + np.array([1.0, 0.0, -1.0, 5.0])
    # row 1: [9, 11] holds 10 (in); row 2: [20, 20] holds 20 (in, both ends inclusive); row 3: [25, 29] misses 30; row 4: [42, 45] misses 40
    t = mm.mae_table(mm.scored(df, p)).set_index(["group", "stat"])
    assert t.loc[("all", "pts"), "coverage"] == 0.5
    assert t.loc[("all", "pts"), "width"] == (2 + 0 + 4 + 3) / 4
    assert t.loc[("rotation", "pts"), "coverage"] == 1.0                      # rows 1 and 2 are the rotation
    assert t.loc[("band: under 10", "pts"), "coverage"] == 0.0                # row 4 alone


def test_paired_comparison_has_the_right_sign_improvement_and_interval():
    df = rows(n=4)
    base = mm.scored(df, preds(df, [2, 2, 2, 2]))
    better = mm.scored(df, preds(df, [1, 1, 1, 1]))
    r = mm.paired(base, better, "pts")
    assert r["diff"] == -1 and r["mae_base"] == 2 and r["mae_cand"] == 1 and r["improvement"] == 0.5
    assert r["ci_lo"] == r["ci_hi"] == -1                                                       # no spread, so a zero-width interval
    noisy = mm.scored(df, preds(df, [0, 4, 0, 4]))                                              # same mean miss as the baseline: no real gain
    z = mm.paired(base, noisy, "pts")
    assert z["diff"] == 0 and z["ci_lo"] < 0 < z["ci_hi"]


def test_paired_interval_matches_the_normal_formula():
    rng = np.random.default_rng(3)
    n = 400
    df = rows(n=4)
    df = pd.concat([df] * (n // 4), ignore_index=True)
    df["person_id"] = range(len(df))
    base_err, cand_err = rng.uniform(2, 6, len(df)), rng.uniform(1.8, 5.6, len(df))
    base = mm.scored(df, preds(df, base_err))
    cand = mm.scored(df, preds(df, cand_err))
    d = cand["err_pts"].to_numpy() - base["err_pts"].to_numpy()
    r = mm.paired(base, cand, "pts")
    assert r["ci_lo"] == pytest.approx(d.mean() - 1.96 * d.std(ddof=1) / np.sqrt(len(d)), abs=1e-3)
    assert r["ci_lo"] < r["diff"] < r["ci_hi"]


def test_paired_needs_the_same_rows_and_enough_of_them():
    df = rows()
    a = mm.scored(df, preds(df, [1, 1, 1, 1]))
    b = a.iloc[::-1].reset_index(drop=True)
    with pytest.raises(ValueError, match="same rows"):
        mm.paired(a, b, "pts")
    one = mm.paired(a, a, "pts", mask=pd.Series([True, False, False, False]))
    assert one["n"] == 1 and np.isnan(one["diff"])


def test_pinball_is_hand_checkable_and_penalizes_bad_ranges():
    a, lo, hi = pd.Series([10.0]), pd.Series([8.0]), pd.Series([12.0])
    assert mm.pinball(a, lo, hi) == pytest.approx(0.1 * 2 + 0.1 * 2)          # inside: 0.1*(10-8) + (1-0.9)*(12-10)
    assert mm.pinball(pd.Series([20.0]), lo, hi) == pytest.approx(0.1 * 12 + 0.9 * 8)   # above both ends
    assert mm.pinball(pd.Series([0.0]), lo, hi) == pytest.approx(0.9 * 8 + 0.1 * 12)    # below both ends
    assert mm.pinball(a, pd.Series([9.0]), pd.Series([11.0])) < mm.pinball(a, lo, hi)   # a tighter range around the result scores better
