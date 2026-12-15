# Release 101: the experiment harness (ML step 5)

Date: 2026-12-15
Branch / PR: feat/ml-harness
Author: (Claude Code)

## What changed
- `scripts/ml_harness.py`: one place that runs any model on the frozen rows, the five tuning folds and the same metrics. The baseline is the first model.
- `scripts/ml_data.py`: loads `ml_dataset_v1` through the SQL warehouse, checks its row count and fingerprint against the manifest, and caches it in `.cache/ml/` (git-ignored).
- `scripts/ml_metrics.py`: average miss (MAE) per stat for all players, the rotation, each minutes band and each season; bias; range coverage and width; the paired comparison with a 95% interval.
- `requirements-ml.txt`: the ML packages, apart from the daily job's. A line in `CLAUDE.md` says how to run it.
- The final test is locked: a model that needs fitting cannot be scored on 2025-26 on unless the validation gate unlocks it. Tuning folds that reach it raise an error.
- One run is logged in the workspace's MLflow: experiment `/Shared/nba-analytics-v2-ml`, run `baseline-v1` (dataset id, fingerprint, source version, git commit, seed, per-fold and pooled metrics, two CSV files).

## Why
Roadmap step 5: every model is scored the same way, and the harness must first reproduce the baseline's known misses or nothing proceeds.

## How to verify
- `.venv/bin/python -m pytest`: 231 passed (208 before, 23 new in `tests/test_ml_harness.py`, `test_ml_metrics.py`, `test_ml_data.py`).
- Real run: `DATABRICKS_WAREHOUSE_ID=<id> .venv/bin/python scripts/ml_harness.py baseline`. On the 29,922 frozen games to 2026-11-17: points 4.665, rebounds 1.917, assists 1.364, minutes 4.915.
- The logged run read back from MLflow equals a fresh local recomputation to the last digit (24 metrics compared).

## The reproduction, in full
- The contract says 4.665 / 1.916 / 1.364 / 4.915 on 29,923 games. The harness matches three exactly. Rebounds is 1.9167, which rounds to 1.917.
- The contract's 1.916 is stale: `docs/predictions-backtest.md` has two rebounds figures, 1.916 (the earlier run, 29,823 games, repeated in its "number to beat" line) and 1.917 (its rerun table, "Everyone (29,923)"). The contract took the earlier one. The harness uses 1.917; the contract text is unchanged until the owner approves the correction.
- The harness has one fewer game than the back-test (29,922 vs 29,923): player 1630208, game 0022500564 (2026-01-13), a "played" row with 0 minutes and 0 stats that has no entry in `player_game_log`. Adding it gives 4.66457, 1.91671, 1.36396 and 4.91507: no rounded figure moves.

## Finding for step 6
The baseline's own 10th to 90th range (the last 10 games) covers only about 64 to 76 percent of rotation results (points 67.5%, rebounds 72.9%, assists 76.3%, minutes 64.5% on the tuning folds), below the contract's 77 to 83 percent band for a model's range. A model's range has to do better.

## Files added or changed
- `scripts/ml_harness.py`, `scripts/ml_data.py`, `scripts/ml_metrics.py` (new); `tests/test_ml_harness.py`, `tests/test_ml_metrics.py`, `tests/test_ml_data.py` (new); `requirements-ml.txt` (new); `.gitignore` (`.cache/`); `CLAUDE.md`; `docs/ml-roadmap.md`; `docs/NEXT.md`.

## Risks and things I am unsure about
- The paired interval is the normal approximation and treats rows as independent. Players in one game are not independent, so the interval is somewhat too narrow; the model card must say so (a game-level bootstrap is an option at step 7).
- The harness runs on a laptop with the CLI login; it is not a Databricks job. Daily scoring is a job at step 8.
- `git_dirty` was True on the logged run (the files were not yet committed); runs made from the merged code will say False.
- The MLflow file store used in one test is deprecated by MLflow; the test opts out for its throwaway folder. Real runs use Databricks.
- A 0-minute "played" row exists in `player_season_games` but not in `player_game_log`; if more such rows exist the two tables disagree about what a played game is (one row in this window).

## Review focus for Codex
The final-test lock, the look-ahead check on the real dates, the fingerprint match, and that nothing in the harness changes the rows it is given.

## Open questions for the owner
1. Approve correcting the contract's rebounds figure from 1.916 to 1.917 (dated decision-log row)?
2. Delete the smoke-test experiment `/Shared/nba-analytics-v2-smoke-test` (id 1492936972408145)?

## Owner walkthrough
Nothing changes in the app. Open the MLflow page: in Databricks, the left menu, Experiments, then `nba-analytics-v2-ml`, or follow the link in the PR. You will see one run called `baseline-v1`. Click it: the Parameters section says which frozen dataset it used and its fingerprint, and the Metrics section lists the average miss for each stat, for all players and for the rotation, on the tuning folds and on the final-test window. Every model from step 6 on will appear in that list beside it, scored the same way, so you can sort by any column. The harness is the referee: it makes sure no model ever trains on a game from after the games it is tested on, and it keeps the final-test games locked away until the validation gate.
