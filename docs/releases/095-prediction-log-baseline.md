# Release 095: the prediction log and the baseline predictor

Date: 2026-12-12
Branch / PR: feat/prediction-log-baseline
Author: (Claude Code)

## What changed
- New gold table `predictions` (`scripts/gold_predictions.py`): the permanent, append-only log of baseline predictions for points, rebounds, assists and minutes, with the 10th to 90th range, for rotation players in upcoming regular-season games.
- A new version of a prediction is added only when its numbers change, and only before tip-off (fail closed: with no tip-off known, the game must be on a later Eastern-time day).
- Ten gates and two warnings (`sql/gold/predictions_gates.sql`, `predictions_warnings.sql`). The build now accepts a quiet day with nothing to append.
- The contract now makes the rotation the primary group for the promotion gate, with the 2026-12-12 decisions in its log. The Documentation dictionary lists the new table.
- Nothing is written to Databricks until the job runs after you merge.

## Why
A log of predictions made before games cannot be created afterward. Starting it now with the baseline gives a real track record by the time a model is ready (`docs/ml-roadmap.md` step 2).

## How to verify
- `.venv/bin/python -m pytest -q`: all pass (`tests/test_gold_predictions.py`: 21, including a clean log passing all ten gates and each of ten corruptions tripping exactly its own gate). App tests: 281 pass.
- The gate SQL ran on the real warehouse against a stand-in source (it parses and the fake rows tripped the slate and blend gates, as they should).
- Not yet run on real data: the PySpark table only runs inside the Databricks job (sub-step 2g, with the owner).

## Files added or changed
- `scripts/gold_predictions.py`: the baseline predictor.
- `sql/gold/predictions_gates.sql`, `sql/gold/predictions_warnings.sql`: checks that recompute the blend independently.
- `scripts/silver_build.py`: registers `predictions` (append only); a quiet day is not an error.
- `tests/test_gold_predictions.py`, `tests/conftest.py` (test Spark session pinned to UTC like Databricks).
- `app/src/lib/docs.ts`: the table in the Documentation dictionary.
- `docs/ml-contract.md`, `docs/ml-roadmap.md`, `docs/NEXT.md`.

## Risks and things I am unsure about
- First real run is in the job. A bug there cannot damage anything old (the table is empty), but a bad row written once stays forever; the gates run on the source rows before anything is written.
- Tip-off times have no AM or PM; I read them as PM, noon as 12. A morning game would be misread (it would look later than it is). Games with an unreadable time are treated as no tip-off known.
- Predictions are only made for games whose tip-off is still ahead or that are on a later Eastern day; a game whose tip-off is known only after it starts is never logged.
- A player's team comes from his latest game, so a just-traded player is predicted for his new team only after he plays for it.

## Review focus for Codex
`transform()` in `gold_predictions.py` (the fail-closed filter, the last-10-games rule, the new-version-only-if-changed join) and the "latest batch only" gates.

## Open questions for the owner
- OK to run the first job build together (2g) after merge?
- The scratch table `workspace.nba_v2_gold._scratch_append_test` is still in Databricks; OK to drop it?

## Owner walkthrough
This builds the notebook the model will be graded on. Every day the job looks at tomorrow's games, writes down what the simple baseline expects each regular player to score, grab and assist, plus a likely range, and files it where nobody can change it. If nothing about a player changed, nothing new is written. After the game we can compare what was written to what happened. Nothing shows in the app yet.
