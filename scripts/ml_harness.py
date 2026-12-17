"""The experiment harness (step 5 of docs/ml-roadmap.md): one place that runs ANY model on the same frozen rows, folds and metrics.

A model is any object with: name (str), needs_fit (bool), seed (int), fit(train_rows) and predict(rows) -> a frame with the same index and
pred_pts, pred_reb, pred_ast, pred_minutes (and optionally lo_<stat>, hi_<stat>: the 10th to 90th range). BaselineModel (the contract's
baseline, no fitting) is the first. The folds come from ml_folds.py; the data from ml_data.py; the metrics from ml_metrics.py.

Two rules the harness enforces (docs/ml-contract.md sections 3 and 5):
  * a fold never trains on a game on or after its test block (checked on the actual dates, every time);
  * THE FINAL TEST IS LOCKED. run_final() refuses any model that needs fitting unless gate=True, which only the validation gate (step 7) sets.
    The baseline needs no fitting, so scoring it on the final window cannot be tuning on it (the contract already says so).

The first test (roadmap step 5): reproduce_contract() scores the baseline on the contract's window and compares it with the contract's misses.
"""
import argparse
import os
import random
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import ml_folds as mf  # noqa: E402
import ml_metrics as mm  # noqa: E402

EXPERIMENT = "/Shared/nba-analytics-v2-ml"
TRACKING_URI = "databricks://DEFAULT"
# The baseline's held-out misses (all players, 2025-26 and 2026-27 games, measured 2026-11-19 before that day's games were in): the rerun table of
# docs/predictions-backtest.md ("Everyone (29,923)"). docs/ml-contract.md section 2 says 1.916 for rebounds, the figure of the back-test's EARLIER run
# (29,823 games); the rerun on the 29,923 games gives 1.917 and so does this harness (1.9167). The contract's figure is stale; a correction needs the owner's approval.
CONTRACT_MAE = {"pts": 4.665, "reb": 1.917, "ast": 1.364, "minutes": 4.915}
CONTRACT_THROUGH = "2026-11-17"


class FinalTestLocked(PermissionError):
    pass


class BaselineModel:
    """The champion at the start: the features table already holds the baseline's prediction (half last-10, half season; the weighted smoother for minutes)
    and its range (the 10th to 90th percentile of the last 10 games), exactly as the prediction log records them."""
    name = "baseline-v1"
    needs_fit = False
    seed = 0

    def fit(self, train: pd.DataFrame) -> None:
        pass

    def predict(self, rows: pd.DataFrame) -> pd.DataFrame:
        out = pd.DataFrame(index=rows.index)
        for s in mm.STATS:
            out[f"pred_{s}"] = rows[f"baseline_{s}"]
            out[f"lo_{s}"] = rows[f"{s}_l10_p10"]
            out[f"hi_{s}"] = rows[f"{s}_l10_p90"]
        return out


@dataclass
class TuningResult:
    per_fold: dict[str, pd.DataFrame] = field(default_factory=dict)

    @property
    def pooled(self) -> pd.DataFrame:
        return pd.concat(self.per_fold.values()).reset_index(drop=True) if self.per_fold else pd.DataFrame()


def _seed(model) -> None:
    random.seed(model.seed)
    np.random.seed(model.seed)


def _check_no_look_ahead(train: pd.DataFrame, test: pd.DataFrame, name: str) -> None:
    if len(train) == 0 or len(test) == 0:
        raise ValueError(f"{name}: empty train or test")
    if train["game_date"].max() >= test["game_date"].min():
        raise ValueError(f"{name}: training data reaches {train['game_date'].max().date()}, on or after the test block's first game {test['game_date'].min().date()}")


def run_tuning(model, df: pd.DataFrame, folds=None) -> TuningResult:
    """Each tuning fold: fit on the blocks before its test block, predict the test block, score. Tuning folds never touch the final test."""
    folds = mf.TUNING_FOLDS if folds is None else folds
    tune = df[df["split"] == "tune"]
    result = TuningResult()
    for f in folds:
        if f.test_to is None or f.test_to >= mf.FIRST_FINAL_BLOCK or f.train_to >= mf.FIRST_FINAL_BLOCK:
            raise FinalTestLocked(f"{f.name} reaches the final test window; tuning folds may only use blocks 0 to {mf.FIRST_FINAL_BLOCK - 1}")
        train = tune[tune["block"] <= f.train_to]
        test = tune[(tune["block"] >= f.test_from) & (tune["block"] <= f.test_to)]
        _check_no_look_ahead(train, test, f.name)
        if model.needs_fit:
            _seed(model)
            model.fit(train.copy())
        sc = mm.scored(test, model.predict(test))
        sc["fold"] = f.name
        result.per_fold[f.name] = sc
    return result


def run_final(model, df: pd.DataFrame, through: str | None = None, gate: bool = False) -> pd.DataFrame:
    """Score on the final test window (2025-26 on; `through` limits it by date). A model that needs fitting is trained once on blocks 0 to 5 first,
    and only if gate=True (the validation gate). The baseline needs no fitting and may always be scored here."""
    if model.needs_fit and not gate:
        raise FinalTestLocked(f"{model.name} needs fitting, so it may not be scored on the final test outside the validation gate")
    train = df[df["block"] < mf.FIRST_FINAL_BLOCK]
    test = df[df["block"] >= mf.FIRST_FINAL_BLOCK]
    if through is not None:
        test = test[test["game_date"] <= pd.Timestamp(through)]
    _check_no_look_ahead(train, test, mf.FINAL_TEST.name)
    if model.needs_fit:
        _seed(model)
        model.fit(train.copy())
    return mm.scored(test, model.predict(test))


def reproduce_contract(df: pd.DataFrame, model=None) -> pd.DataFrame:
    """The harness's first test: the baseline on the contract's window against the contract's misses, to three decimals."""
    sc = run_final(model or BaselineModel(), df, through=CONTRACT_THROUGH)
    rows = []
    for s in mm.STATS:
        ours = float(sc[f"err_{s}"].mean())
        rows.append({"stat": s, "games": len(sc), "harness": round(ours, 3), "contract": CONTRACT_MAE[s], "diff": round(round(ours, 3) - CONTRACT_MAE[s], 3), "match": round(ours, 3) == CONTRACT_MAE[s]})
    return pd.DataFrame(rows)


# ---- provenance and logging

def git_state() -> dict:
    def run(*a):
        return subprocess.run(["git", *a], capture_output=True, text=True).stdout.strip()
    return {"git_commit": run("rev-parse", "HEAD"), "git_dirty": bool(run("status", "--porcelain", "scripts", "tests", "requirements-ml.txt"))}


def summary_metrics(prefix: str, sc: pd.DataFrame) -> dict[str, float]:
    """The numbers worth a column on the MLflow leaderboard: per stat MAE for all players and the rotation, and the range's coverage for the rotation."""
    t = mm.mae_table(sc)
    out = {}
    for group, tag in (("all", "all"), ("rotation", "rot")):
        for _, r in t[t["group"] == group].iterrows():
            out[f"{prefix}_{tag}_mae_{r['stat']}"] = float(r["mae"])
            if tag == "rot" and "coverage" in r and pd.notna(r.get("coverage")):
                out[f"{prefix}_rot_coverage_{r['stat']}"] = float(r["coverage"])
                out[f"{prefix}_rot_pinball_{r['stat']}"] = float(r["pinball"])
    return out


def log_run(model, tuning: TuningResult, final: pd.DataFrame | None, manifest: dict, tracking_uri: str = TRACKING_URI, experiment: str = EXPERIMENT) -> str:
    import mlflow
    mlflow.set_tracking_uri(tracking_uri)
    mlflow.set_experiment(experiment)
    with mlflow.start_run(run_name=model.name) as run:
        mlflow.log_params({"model": model.name, "seed": model.seed, "needs_fit": model.needs_fit, "dataset_id": manifest["dataset_id"],
                           "dataset_fingerprint": manifest["fingerprint"], "dataset_source_version": manifest["source_version"],
                           "dataset_rows": manifest["row_count"], "folds": mf.folds_json(), **git_state()})
        pooled = tuning.pooled
        mlflow.log_metrics(summary_metrics("tune", pooled))
        for name, sc in tuning.per_fold.items():
            mlflow.log_metrics({f"{name}_all_mae_{s}": float(sc[f"err_{s}"].mean()) for s in mm.STATS})
        mlflow.log_text(mm.mae_table(pooled).to_csv(index=False), "tuning_metrics.csv")
        if final is not None:
            mlflow.log_metrics(summary_metrics("final", final))
            mlflow.log_text(mm.mae_table(final).to_csv(index=False), "final_metrics.csv")
        return run.info.run_id


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("what", choices=["baseline", "ridge", "quantile", "gbm"], help="the model to run")
    ap.add_argument("--dataset", default="v1")
    ap.add_argument("--no-log", action="store_true", help="do not log to MLflow")
    args = ap.parse_args(argv)
    import ml_data
    df, manifest = ml_data.load_dataset(args.dataset)
    if args.what == "ridge":
        import ml_models
        base = run_tuning(BaselineModel(), df).pooled
        for alpha in ml_models.ALPHAS:     # every setting tried is logged; chosen on the tuning folds only, the final test stays locked
            model = ml_models.RidgeMiss(alpha)
            tuning = run_tuning(model, df)
            for stat in mm.STATS:
                r = mm.paired(base, tuning.pooled, stat)
                print(f"{model.name:18s} {stat:8s} mae {r['mae_cand']:.4f} vs {r['mae_base']:.4f}  {r['improvement']*100:+.2f}%  CI of diff [{r['ci_lo']:+.4f}, {r['ci_hi']:+.4f}]")
            if not args.no_log:
                print("logged run", log_run(model, tuning, None, manifest))
        return 0
    if args.what == "gbm":
        import ml_models
        base = run_tuning(BaselineModel(), df)
        rot = base.pooled["is_rotation"].astype(bool)
        for depth, lr, iters in ml_models.GBM_SETTINGS:
            model = ml_models.GbmMiss(depth, lr, iters)
            tuning = run_tuning(model, df)
            for stat in mm.STATS:
                a, r = mm.paired(base.pooled, tuning.pooled, stat), mm.paired(base.pooled, tuning.pooled, stat, rot)
                print(f"{model.name:16s} {stat:8s} all {a['mae_cand']:.4f} vs {a['mae_base']:.4f} {a['improvement']*100:+.2f}% CI [{a['ci_lo']:+.4f},{a['ci_hi']:+.4f}] | rotation {r['improvement']*100:+.2f}% CI [{r['ci_lo']:+.4f},{r['ci_hi']:+.4f}]")
            print("  points by fold %:", {k: round(mm.paired(base.per_fold[k].reset_index(drop=True), tuning.per_fold[k].reset_index(drop=True), "pts")["improvement"] * 100, 2) for k in tuning.per_fold})
            if not args.no_log:
                print("logged run", log_run(model, tuning, None, manifest))
        return 0
    if args.what == "quantile":
        import ml_models
        base = run_tuning(BaselineModel(), df).pooled
        for depth, lr, iters in ml_models.QUANTILE_SETTINGS:
            model = ml_models.QuantileRange(depth, lr, iters)
            tuning = run_tuning(model, df)
            tb, tq = mm.mae_table(base).set_index(["group", "stat"]), mm.mae_table(tuning.pooled).set_index(["group", "stat"])
            for stat in mm.STATS:
                print(f"{model.name:24s} {stat:8s} rotation coverage {tb.loc[('rotation', stat), 'coverage']:.3f} -> {tq.loc[('rotation', stat), 'coverage']:.3f}   "
                      f"width {tb.loc[('rotation', stat), 'width']:.2f} -> {tq.loc[('rotation', stat), 'width']:.2f}   all-player coverage {tq.loc[('all', stat), 'coverage']:.3f}")
            if not args.no_log:
                print("logged run", log_run(model, tuning, None, manifest))
        return 0
    model = BaselineModel()
    tuning = run_tuning(model, df)
    final = run_final(model, df)   # allowed: the baseline needs no fitting
    repro = reproduce_contract(df, model)
    print(repro.to_string(index=False))
    print("tuning pooled rows:", len(tuning.pooled), "| final rows:", len(final))
    if not args.no_log:
        print("logged run", log_run(model, tuning, final, manifest))
    return 0 if bool(repro["match"].all()) else 2


if __name__ == "__main__":
    sys.exit(main())
