# Release 097: the ml_features table and the leakage test

Date: 2026-12-12
Branch / PR: feat/ml-features
Author: (Claude Code)

## What changed
- New gold table `ml_features` (`scripts/gold_ml_features.py`): one row per played regular-season player-game from 2022-23 on (108,559 rows on today's data), with the real result (`label_*`) and only pre-game features, exactly the list you approved on 2026-12-12.
- 14 gates (`sql/gold/ml_features_gates.sql`) that recompute the rows, labels, last-10, season and baseline numbers independently in SQL; 2 warnings.
- The leakage test (`tests/test_gold_ml_features.py`): scramble the target game and everything after it, and no feature may move. It also plants a leak to prove it notices: with the leak, 37 columns move; without it, none.
- The build accepts a gates file that starts with its own `WITH` clause (small change in `scripts/silver_build.py`, tested).
- The Documentation dictionary lists the table.

## Why
Step 3 of `docs/ml-roadmap.md`: a model can only be trusted if it learns from features that never saw the answer.

## How to verify
- `.venv/bin/python -m pytest -q`: all pass (`tests/test_gold_ml_features.py`: 21, including hand-computed values and a corrupted-copy test for each of the 14 gates). App tests: 281 pass.
- Dry run on REAL data (the four input tables pulled read-only and the real `transform()` run locally with strict arithmetic): 108,559 rows, 0 duplicate keys, and all 14 gates read 0. This found one real problem a synthetic test could not (a traded player, Buddy Hield, played 84 regular-season games in 2023-24, past my 82-game history window); fixed with a 100-game window and divide-safe maths.
- The table's baseline reproduces the contract's baseline numbers to within about 1% (MAE on 2025-26 and 2026-27, all players): points 4.649 vs 4.665, rebounds 1.911 vs 1.916, assists 1.361 vs 1.364, minutes 4.866 vs 4.915. Rotation players only: points 5.235, rebounds 2.031, assists 1.561, minutes 4.522.
- Not yet run in the job (sub-step: first job build, with the owner).

## Files added or changed
- `scripts/gold_ml_features.py`: the feature table.
- `sql/gold/ml_features_gates.sql`, `sql/gold/ml_features_warnings.sql`.
- `tests/test_gold_ml_features.py`, `tests/test_silver_build.py`, `scripts/silver_build.py`.
- `app/src/lib/docs.ts`: the table in the dictionary.
- `docs/ml-roadmap.md`, `docs/NEXT.md`.

## Risks and things I am unsure about
- The small gap to the contract's baseline numbers (up to 1%) is because the earlier back-test and this table cut their windows a little differently (for example, the back-test's windows can include non-regular games). Step 5 (the harness) must reproduce the contract numbers or explain the gap; I have not forced them to match.
- `position` is the roster label as written, from the newest roster snapshot of the season, so a mid-season change could leak in. Positions rarely change. It is the one known imperfection; the model card will say so. If you would rather be strict, I can switch to the previous season's label.
- 249 player-seasons have no listed position (shown as "Not listed", 7,880 rows); the warning logs them.
- First job run is untested on Databricks itself (strict ANSI arithmetic and Spark 4 differ slightly from my local Spark). A failure would turn the daily sync red until fixed, but cannot damage anything else.
- Injury data is deliberately not included (your decision); it comes as step 3b.

## Review focus for Codex
`WINDOW_END` in every window (nothing may look at the current row), the percentile and weighted-average expressions, and the opponent join.

## Open questions for the owner
- Keep `position` as is, or switch to the previous season's label?

## Owner walkthrough
This builds the practice book a model learns from: for every past game, what a player really did, next to only the things we could have known before the game started (his recent form, rest, home or away, how good the opponent's defense had been). A special test then hides the answers from the future and checks that nothing in the "known before" columns changes, so a model cannot cheat. Nothing shows in the app.
