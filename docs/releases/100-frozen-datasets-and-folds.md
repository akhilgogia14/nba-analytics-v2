# Release 100: frozen datasets and time-based folds (ML step 4)

Date: 2026-12-15
Branch / PR: feat/ml-folds-freeze
Author: (Claude Code)

## What changed
- `scripts/ml_folds.py`: the fold rules. Each season is two blocks (H1 Oct-Dec, H2 Jan on), numbered from 0 (2022-23 H1). Five expanding-window tuning folds (fold k trains on blocks 0 to k-1, tests on block k) and an open-ended final test (blocks 6 and up, 2025-26 on; trained once on blocks 0-5, not retrained inside the window).
- `scripts/ml_freeze.py`: makes a frozen copy of `ml_features` pinned at one Delta version, adds `block`, `block_label` and `split`, runs 18 gates, and records a manifest row.
- Two new tables in Databricks (the only change there): `workspace.nba_v2_gold.ml_dataset_v1` (108,858 rows) and `workspace.nba_v2_gold.ml_dataset_manifest` (one row). Both are append-only. Nothing was dropped or edited.
- Docs: roadmap Step 4 decisions, and a dated row in the contract's decision log (2026-12-15, owner).

## Why
Every model has to be scored on exactly the same rows, and time must only move forward (docs/ml-contract.md section 3). A copy, not only a version number, because Databricks removes old table versions on its own schedule.

## How to verify
- `.venv/bin/python -m pytest`: 208 passed (184 before, 24 new in `tests/test_ml_folds.py`).
- Freeze run: "frozen workspace.nba_v2_gold.ml_dataset_v1: 108858 rows, games 2022-10-18 to 2026-12-13, fingerprint 8ac9c1eef27e6a10..., 18 gates pass, manifest row written".
- Done-when check: the fingerprint of `ml_features VERSION AS OF 9` run twice and of the frozen table are all `8ac9c1eef27e6a10...` over 108,858 rows.
- Per-block counts match the design diagram exactly (block 0: 10,911 ... block 8: 7,590); `delta.appendOnly` is true on the frozen table.

## Files added or changed
- `scripts/ml_folds.py`, `scripts/ml_freeze.py` (new), `tests/test_ml_folds.py` (new).
- `docs/ml-roadmap.md`, `docs/ml-contract.md`, `docs/NEXT.md`.

## Risks and things I am unsure about
- The manifest's `git_commit` is `52b5001` (main when I started), because I froze before committing these scripts. The PR carries the code.
- The final test is a fixed model, now nearly two seasons stale by December 2026; this is harder on a model than production retraining. Revisit at step 8.
- Fold 1 trains on only 10,911 rows (kept by the owner's choice; read its results as thin).
- A frozen table can still be dropped by someone with the right access (append-only blocks edits and deletes of rows, not DROP).
- The freeze script is run by hand (needs the Databricks CLI login); it is not part of the daily job.
- `v1` holds the games to 2026-12-13. The contract's baseline numbers were measured on 29,923 games to 2026-11-19, so step 5 must filter by date to reproduce them.

## Review focus for Codex
The block rule (October starts H1; season is the year the season ends), that no fold trains on or after its test block, and that the gates recompute rather than trust the stored columns.

## Open questions for the owner
None. Step 5 starts on "go step 5".

## Owner walkthrough
Nothing changes in the app. Behind the scenes there are now two new tables. `ml_dataset_v1` is a locked copy of the model's input table as it stood on 15 December 2026: you can read it but the database refuses to change or delete its rows. Each row has a "block" (which half-season it belongs to) and a "split" (tune, or final test). `ml_dataset_manifest` is the logbook: one line per frozen copy saying which version it came from, how many rows, and a fingerprint. If a single number in the copy changed, the fingerprint would change too. The folds are the practice exams: five of them, each trains on everything before a block and is scored on that block, and the final test (2025-26 onward) stays locked away until the validation gate.
