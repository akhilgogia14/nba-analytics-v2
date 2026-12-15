import re
import sys
from datetime import date, timedelta
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import ml_folds as mf  # noqa: E402
import ml_harness as h  # noqa: E402
import ml_metrics as mm  # noqa: E402


def make_df(per_block=40, seed=0):
    """Blocks 0 to 8 (2022-23 H1 to 2026-27 H1) of synthetic rows with every column the harness reads."""
    rng = np.random.default_rng(seed)
    rows = []
    for block in range(9):
        season = 2023 + block // 2
        start = date(season - 1, 10, 20) if block % 2 == 0 else date(season, 1, 10)
        for i in range(per_block):
            base = {s: float(rng.uniform(2, 30)) for s in mm.STATS}
            row = {"person_id": 1 + i % 5, "game_id": f"g{block}{i:03d}", "game_date": pd.Timestamp(start + timedelta(days=i)), "season": season,
                   "season_label": f"{season - 1}-{str(season)[2:]}", "block": block, "split": "tune" if block < 6 else "final_test",
                   "is_rotation": i % 2 == 0, "minutes_l10_mean": float(5 + (i * 3) % 40), "_row_hash": f"h{block}{i}"}
            for s in mm.STATS:
                row[f"label_{s}"] = base[s] + float(rng.normal(0, 3))
                row[f"baseline_{s}"] = base[s]
                row[f"{s}_l10_p10"], row[f"{s}_l10_p90"] = base[s] - 4, base[s] + 4
            rows.append(row)
    return pd.DataFrame(rows)


class Stub:
    """A model that needs fitting: it predicts the mean of the training labels (and remembers what it saw)."""
    name, needs_fit, seed = "stub", True, 7

    def __init__(self):
        self.seen, self.noise = [], []

    def fit(self, train):
        self.seen.append((int(train["block"].min()), int(train["block"].max()), len(train)))
        self.means = {s: float(train[f"label_{s}"].mean()) for s in mm.STATS}
        self.noise.append(float(np.random.rand()))     # the harness seeds numpy before every fit

    def predict(self, rows):
        return pd.DataFrame({f"pred_{s}": self.means[s] for s in mm.STATS}, index=rows.index)


def test_baseline_predicts_the_stored_baseline_and_its_range():
    df = make_df()
    p = h.BaselineModel().predict(df)
    assert p["pred_pts"].equals(df["baseline_pts"]) and p["lo_reb"].equals(df["reb_l10_p10"]) and p["hi_minutes"].equals(df["minutes_l10_p90"])
    assert not h.BaselineModel.needs_fit


def test_tuning_runs_five_folds_testing_blocks_1_to_5_only():
    res = h.run_tuning(h.BaselineModel(), make_df())
    assert list(res.per_fold) == ["fold1", "fold2", "fold3", "fold4", "fold5"]
    for k, (name, sc) in enumerate(res.per_fold.items(), start=1):
        assert set(sc["block"]) == {k} and (sc["fold"] == name).all()
    assert set(res.pooled["block"]) == {1, 2, 3, 4, 5}          # block 0 is training only, blocks 6+ are the final test
    assert len(res.pooled) == 5 * 40


def test_a_fitting_model_sees_only_earlier_blocks_in_each_fold():
    m = Stub()
    h.run_tuning(m, make_df())
    assert m.seen == [(0, k - 1, 40 * k) for k in range(1, 6)]   # fold k trains on blocks 0 to k-1, never the test block or later


def test_a_planted_look_ahead_is_caught():
    df = make_df()
    df.loc[(df["block"] == 0) & (df["person_id"] == 1), "game_date"] = pd.Timestamp("2026-06-01")   # a training row dated after the test blocks
    with pytest.raises(ValueError, match="on or after the test block"):
        h.run_tuning(h.BaselineModel(), df)


def test_tuning_folds_may_not_reach_the_final_test():
    with pytest.raises(h.FinalTestLocked):
        h.run_tuning(h.BaselineModel(), make_df(), folds=[mf.Fold("sneaky", train_to=5, test_from=6, test_to=6)])
    with pytest.raises(h.FinalTestLocked):
        h.run_tuning(h.BaselineModel(), make_df(), folds=[mf.FINAL_TEST])


def test_the_final_test_is_locked_to_models_that_need_fitting():
    df = make_df()
    with pytest.raises(h.FinalTestLocked):
        h.run_final(Stub(), df)
    sc = h.run_final(h.BaselineModel(), df)                      # the baseline needs no fitting
    assert set(sc["block"]) == {6, 7, 8} and len(sc) == 3 * 40
    m = Stub()
    sc = h.run_final(m, df, gate=True)                           # only the validation gate unlocks it; trained once on blocks 0-5
    assert m.seen == [(0, 5, 6 * 40)] and set(sc["block"]) == {6, 7, 8}


def test_final_test_through_limits_by_date():
    df = make_df()
    cut = df[df["block"] == 7]["game_date"].sort_values().iloc[9]
    sc = h.run_final(h.BaselineModel(), df, through=str(cut.date()))
    assert sc["game_date"].max() <= cut and set(sc["block"]) == {6, 7} and len(sc) == 40 + 10


def test_two_runs_on_the_same_data_give_identical_results():
    df = make_df()
    a, b = h.run_tuning(h.BaselineModel(), df).pooled, h.run_tuning(h.BaselineModel(), df).pooled
    pd.testing.assert_frame_equal(a, b)
    m1, m2 = Stub(), Stub()
    x, y = h.run_tuning(m1, df).pooled, h.run_tuning(m2, df).pooled
    pd.testing.assert_frame_equal(x, y)
    assert m1.noise == m2.noise                                  # the seed is set before every fit, so even random parts repeat


def test_the_harness_does_not_change_the_data_it_is_given():
    df = make_df()
    before = df.copy(deep=True)
    h.run_tuning(Stub(), df)
    h.run_final(h.BaselineModel(), df)
    pd.testing.assert_frame_equal(df, before)


def test_reproduce_contract_compares_to_three_decimals_and_ignores_games_after_the_cut():
    df = make_df()
    final = df["block"] >= 6
    for s, v in h.CONTRACT_MAE.items():
        df.loc[final, f"label_{s}"] = df.loc[final, f"baseline_{s}"] + v           # every miss is exactly the contract's figure
    late = final & (df["game_date"] > pd.Timestamp(h.CONTRACT_THROUGH))
    df.loc[late, "label_pts"] = df.loc[late, "baseline_pts"] + 99                  # games after the cut must not count
    df.loc[final & ~late, "label_pts"] = df.loc[final & ~late, "baseline_pts"] + h.CONTRACT_MAE["pts"]
    out = h.reproduce_contract(df)
    assert out["match"].all(), out
    assert out["harness"].tolist() == [h.CONTRACT_MAE[s] for s in mm.STATS]
    df.loc[final & ~late, "label_reb"] += 0.002                                    # off by 0.002: must be reported as a mismatch
    assert not h.reproduce_contract(df).set_index("stat").loc["reb", "match"]


def test_summary_metrics_names_are_valid_mlflow_names():
    df = make_df()
    m = h.summary_metrics("tune", h.run_tuning(h.BaselineModel(), df).pooled)
    assert {"tune_all_mae_pts", "tune_rot_mae_minutes", "tune_rot_coverage_reb"} <= set(m)
    assert all(re.fullmatch(r"[A-Za-z0-9_\-. /]+", k) for k in m)


def test_log_run_records_data_version_code_version_and_metrics(tmp_path, monkeypatch):
    mlflow = pytest.importorskip("mlflow")
    monkeypatch.setenv("MLFLOW_ALLOW_FILE_STORE", "true")   # MLflow's own opt-out for a throwaway local store in this test (real runs go to Databricks)
    df = make_df()
    model = h.BaselineModel()
    manifest = {"dataset_id": "vtest", "fingerprint": "a" * 64, "source_version": 9, "row_count": len(df)}
    uri = f"file://{tmp_path}/mlruns"
    run_id = h.log_run(model, h.run_tuning(model, df), h.run_final(model, df), manifest, tracking_uri=uri, experiment="harness-test")
    run = mlflow.tracking.MlflowClient(uri).get_run(run_id)
    p = run.data.params
    assert p["dataset_fingerprint"] == "a" * 64 and p["dataset_source_version"] == "9" and p["model"] == "baseline-v1" and "git_commit" in p and p["seed"] == "0"
    assert "tune_all_mae_pts" in run.data.metrics and "final_rot_mae_minutes" in run.data.metrics and "fold3_all_mae_ast" in run.data.metrics
