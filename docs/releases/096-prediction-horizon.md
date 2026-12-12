# Release 096: predict only the next few days

Date: 2026-12-12
Branch / PR: fix/prediction-horizon
Author: (Claude Code)

## What changed
- The baseline predictor now covers games today and on the next 2 Eastern-time days only (`HORIZON_DAYS = 2` in `scripts/gold_predictions.py`).
- One new test. The contract notes the horizon.

## Why
The first job run (after release 095) logged 54,592 rows covering every remaining game to April. Predictions months ahead are noise, and each new game would have added tens of thousands of new versions daily.

## How to verify
- `.venv/bin/python -m pytest -q`: all pass (`tests/test_gold_predictions.py`: 22).
- After merge and the next job run, the table should only gain rows for games within 2 days.

## Files added or changed
- `scripts/gold_predictions.py`, `tests/test_gold_predictions.py`, `docs/ml-contract.md`, `docs/NEXT.md`.

## Risks and things I am unsure about
- The 54,592 rows from the first run stay unless the table is dropped and rebuilt (the table is append-only). They do no harm to scoring (the last version before tip-off is the one scored) but are clutter. I asked the owner before dropping.
- Two days is my call; a longer horizon is a one-line change.

## Review focus for Codex
The horizon filter in `transform()`.

## Open questions for the owner
- Drop and rebuild `predictions`, and drop the scratch table `_scratch_append_test`?

## Owner walkthrough
The prediction notebook was filling up with guesses for games months away. It now only writes down predictions for today and the next two days, which is when they are useful.
