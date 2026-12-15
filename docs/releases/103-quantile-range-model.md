# Release 103: quantile range model (ML step 6, model 2 of 4)

Date: 2026-12-15
Branch / PR: feat/ml-quantile
Author: (Claude Code)

## What changed
- `scripts/ml_models.py`: `QuantileRange`. Gradient boosting trained with the quantile loss to predict the 10th and 90th values of each stat directly (8 models: 4 stats x 2 ends). Inputs: the stat's own rolling columns (last 5, last 10, spread, 10th/90th of last 10, weighted, season) plus the baseline, minutes, rotation flag and the context features. The point forecast stays the baseline's, so it is judged on the range only.
- `ml_metrics.py`: new pinball loss (the standard score for a 10th/90th range: lower is better; penalizes ranges that are too narrow, too wide or misplaced), shown in the rotation summary of every run.
- `ml_harness.py quantile`: runs three settings (depth 3/4/6) on the five tuning folds, logs each to MLflow. Final test untouched (locked).
- 3 new tests (238 pass).

## Result (tuning folds, rotation players, 40,248 games)
| Stat | Baseline range covers | Quantile (depth 6) covers | Width, baseline -> model | Pinball, baseline -> model |
|---|---|---|---|---|
| Points | 67.5% | 78.2% | 13.4 -> 16.2 | 2.595 -> 2.321 (-10.6%) |
| Rebounds | 72.9% | 80.0% | 5.2 -> 6.5 | 1.007 -> 0.903 (-10.3%) |
| Assists | 76.3% | 85.6% | 3.9 -> 5.2 | 0.761 -> 0.695 (-8.7%) |
| Minutes | 64.5% | 79.5% | 11.2 -> 14.4 | 2.355 -> 2.076 (-11.8%) |

- Contract band is 77 to 83%: points, rebounds and minutes are inside; assists overshoots (85.6%; assists are whole numbers, and a range ending on a whole number counts the result as inside, so the 80% target is hard to hit exactly).
- Points coverage by fold (rotation): 74.6%, 79.1%, 79.4%, 78.0%, 79.9%. Fold 1 (thinnest training data) is the low one.
- Depth 6 was chosen on the tuning folds: best or tied on pinball for all four stats. Depth 3 and 4 are logged too.
- The ranges are wider than the baseline's. That is expected: the baseline's range was too narrow (it covered 65 to 76% against a target of 80%).

## What it means
Learning the range fixes the baseline's biggest known fault (ranges that claim 80% but cover about 70%) without changing the forecast. This is the first candidate that clearly helps. It does not move the point forecast, so it does not by itself clear the point-forecast bar; it is a candidate for the range part of the gate (step 7).

## Risks and things I am unsure about
- Coverage is judged on the tuning folds, which the settings were also picked on; the final test is the honest check, at the gate.
- Players under 10 minutes and thin early-season games were not examined separately here; the step 7 report will break the range down by group.
- Same independence caveat as release 101 for any interval.

## Owner walkthrough
Nothing changes in the app. In MLflow (`nba-analytics-v2-ml`), three new runs `quantile-range-d3-i150`, `-d4-i250`, `-d6-i250`. Sort by `tune_rot_coverage_pts`: the baseline sits near 0.675, the new ones near 0.78 to 0.80, which is the "80% of results land inside the range" you asked for. `tune_rot_pinball_*` is the new fairness score for ranges; lower is better. What it means in plain words: when the baseline says "likely 14 to 26 points", about a third of the time reality fell outside; the new model's range is a bit wider and is right about four times in five.
