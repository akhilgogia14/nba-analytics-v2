# Release 102: first model, ridge on the baseline's miss (ML step 6, model 1 of 4)

Date: 2026-12-15
Branch / PR: feat/ml-ridge
Author: (Claude Code)

## What changed
- `scripts/ml_models.py` (new): `RidgeMiss`. For each of points, rebounds, assists and minutes it predicts the baseline's miss (actual minus baseline) from 16 context features plus the four baseline forecasts, and adds it to the baseline. Ridge = linear regression with a penalty on large coefficients, inputs on one scale, gaps filled with the training median plus a "was missing" flag. Its range is the baseline's range moved by the same miss.
- `ml_harness.py ridge`: runs four penalty strengths (1, 10, 100, 1000) on the five tuning folds and logs each as a run in `/Shared/nba-analytics-v2-ml`. The final test was not touched (the model is locked out of it by the harness).
- `scikit-learn==1.10.0` added to `requirements-ml.txt`; 4 tests (235 pass in all).

## Result (tuning folds, 64,703 games, versus `baseline-v1`)
| Stat | Baseline | Best ridge (penalty 1000) | Change | Interval of the difference |
|---|---|---|---|---|
| Points | 4.6579 | 4.6593 | 0.03% worse | -0.005 to +0.007 (no difference) |
| Rebounds | 1.9207 | 1.9237 | 0.16% worse | +0.001 to +0.005 (worse) |
| Assists | 1.3512 | 1.3487 | 0.18% better | -0.004 to -0.001 (better, tiny) |
| Minutes | 4.9388 | 4.9566 | 0.36% worse | +0.012 to +0.024 (worse) |

- Nothing comes near the contract's bar (1% lower). Rotation players: points +0.14%, rebounds -0.03%, assists +0.26%, minutes +0.12%.
- By fold, points: fold 1 -1.15% (thin training data), folds 2 to 5: +0.4, -0.2, +0.5, +0.6%.
- Weakest group: players under 10 minutes (points 1.35% worse).
- The range did not improve: rotation points coverage 64.7% (baseline 67.5%; band 77 to 83%).
- Penalty 1000 was chosen by the tuning-fold numbers (lowest pooled miss on three of four stats); lighter penalties were slightly worse on every stat except assists (+0.16%, equal to the best).

## What it means
A straight-line model on schedule and opponent context finds almost nothing the last-10 plus season blend does not already hold. The context features are weak at the level of one player's game, at least linearly. A fitted-to-squares model also targets the average miss, while we are scored on the absolute miss, which favours the middle value; trees (model 3) and the quantile model (model 2) address that.

## Risks and things I am unsure about
- The interval treats games as independent (see release 101).
- The penalty is one number for all stats; per-stat tuning is possible but the gain would be small against a 1% bar.
- Position is not used (text column); injuries come in step 3b.

## Owner walkthrough
Nothing changes in the app. In Databricks, Experiments, `nba-analytics-v2-ml`: there are now four more runs named `ridge-miss-a1` to `ridge-miss-a1000` beside `baseline-v1`. Sort by `tune_rot_mae_pts` (points, rotation players) and compare. The answer so far: simple schedule and opponent effects do not beat the baseline. That is a finding, not a failure; it tells us where the real signal is not. `scripts/ml_models.py` holds the model, and `tests/test_ml_models.py` proves it learns an effect when one exists.
