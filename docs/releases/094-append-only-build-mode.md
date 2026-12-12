# Release 094: append-only build mode (step 2b of the prediction log)

Date: 2026-12-12
Branch / PR: feat/prediction-log-append-mode
Author: (Claude Code)

## What changed
- `scripts/silver_build.py` gets an `append_only` option for a table in `TABLES`. Such a table is created with Delta's `appendOnly` setting, merged with insert only, and checked by "every source row landed" instead of "table equals source".
- No table uses it yet; nothing in Databricks changes on merge.
- `docs/ml-roadmap.md` records the Step 2 decisions and status.

## Why
The prediction log must never be edited or deleted (see `docs/ml-contract.md`). The database itself should refuse edits, not just our code.

## How to verify
- `.venv/bin/python -m pytest -q`: 140 passed.
- Scratch table `workspace.nba_v2_gold._scratch_append_test` on the real warehouse: insert-only merge works and a second run adds only new rows; `UPDATE`, `DELETE` and the normal merge all fail with `DELTA_CANNOT_MODIFY_APPEND_ONLY`; change data feed stays on.

## Files added or changed
- `scripts/silver_build.py`: the append-only mode.
- `tests/test_silver_build.py`: a test for it.
- `docs/ml-roadmap.md`: decisions and status for Step 2.

## Risks and things I am unsure about
- An append-only table cannot be corrected by editing; a wrong row stays and is superseded by a later version. That is the point, but dropping the table is the only reset.
- The scratch table is still in Databricks until you approve dropping it.

## Review focus for Codex
The `append` branches in `build()`, and that normal tables behave exactly as before.

## Open questions for the owner
- OK to drop the scratch table `workspace.nba_v2_gold._scratch_append_test`?

## Owner walkthrough
We added a switch to the table builder: "this table is a log." For a log, the database itself refuses any change to old rows, and the build only adds new ones. Nothing visible changes yet. The next step builds the actual predictions table that uses it.
