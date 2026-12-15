# Release 104: gradient boosting on the baseline's miss (ML step 6, model 3 of 4)

Date: 2026-12-15
Branch / PR: feat/ml-gbm
Author: (Claude Code)

## What changed
- `scripts/ml_models.py`: `GbmMiss`. Per stat, gradient boosting predicts the baseline's miss (actual minus baseline) from every rolling column, the four baselines, the rotation flag and the context features; added back to the baseline. Trained on absolute error (aims at the median miss) because the score is average absolute miss. Range = baseline's range moved by the predicted miss.
- `ml_harness.py gbm`: three settings (depth 3/4/6) on the five tuning folds, each logged to MLflow. Final test untouched (locked).
- 2 new tests (240 in all).

## Result (tuning folds, depth 6, versus `baseline-v1`)
| Stat | All players | Rotation players | Interval of the difference (rotation) |
|---|---|---|---|
| Points | 4.6010 vs 4.6579, 1.22% lower | 0.77% lower | -0.047 to -0.033 |
| Rebounds | 1.8912 vs 1.9207, 1.53% lower | 1.03% lower | -0.025 to -0.018 |
| Assists | 1.3188 vs 1.3512, 2.40% lower | 1.42% lower | -0.025 to -0.019 |
| Minutes | 4.8640 vs 4.9388, 1.51% lower | 1.87% lower | -0.094 to -0.076 |

- Every interval excludes zero. Rebounds, assists and minutes clear the 1% bar for rotation players; points (0.77%) does not yet.
- No group is worse than the baseline. Smallest gains: players at 30+ minutes (points 0.5%) and season 2022-23 (0.7%). Largest: under-10-minute players (assists 8.6%).
- Points by fold: +0.7, +1.7, +1.3, +1.4, +1.3% (fold 1, thinnest training data, is lowest).
- Depth 6 is best or within 0.02 points of best on every stat; depth 3 and 4 are logged too.
- Its range is not better than the baseline's (it is just moved): coverage still about 64 to 76%; the quantile model (release 103) supplies the range.

## What it means, honestly
- Part of the gain is a plain shift to the median: scoring is skewed, so a forecast a little below the average has a smaller average absolute miss. The model's bias moved from -0.23 to -0.66 points. A constant shift to the median alone gains 0.3% (points), 0.5% (rebounds), 0.8% (assists), 0% (minutes). So the model itself adds roughly 0.9, 1.0, 1.6 and 1.5 points of percentage on top.
- The forecast is therefore a "typical" value (median), not the average. If the app labels it "expected", that wording needs care at step 8.
- These are tuning-fold results and the settings were chosen on them; the final test is the honest check (step 7).

## Risks and things I am unsure about
- Same independence caveat on the interval as release 101.
- A median-targeting forecast is not a drop-in for the averages that sums (such as a team total) would use.
- Minimum leaf size (200 games) and learning rates were not tuned beyond three settings.

## Owner walkthrough
Nothing changes in the app. In MLflow, three new runs `gbm-miss-d3-i150`, `-d4-i300`, `-d6-i300`. Sort by `tune_rot_mae_pts`: baseline 5.270; the new ones are lower. This is the first model whose forecasts are measurably more accurate than the baseline's, though only by one to two percent, which is typical for sports data. About a third of that gain is the model learning to forecast the middle value rather than the average.
