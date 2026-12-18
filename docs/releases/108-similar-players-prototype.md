# Release 108: similar players against a defense, prototype (player-matchup assignment 02)

Date: 2026-12-17
Branch / PR: feat/similar-players-prototype
Author: (Claude Code)

## What changed
- New read-only analysis: `scripts/analysis/similar_players_core.py` (the arithmetic) and `similar_players.py` (the study), with 9 tests.
- Findings and four decisions for the owner in `docs/similar-players-prototype.md`.
- No screen, table, route or deploy change. Tuning seasons only; the locked final test window is not read.

## Why
The brief asks for a reproducible prototype before anything is built. The result changes the plan, so it comes first.

## How to verify
- `.venv/bin/python -m pytest tests/test_similar_players_core.py -q` (9 pass), and the full Python suite below.
- `DATABRICKS_WAREHOUSE_ID=<id> .venv/bin/python scripts/analysis/similar_players.py --cache <file>.parquet` (about 2.5 minutes after the first extract) prints every table quoted in the note.
- Hand audit: one case recomputed from silver with independent SQL, mean -3.7412 on both paths.

## Files added or changed
`scripts/analysis/similar_players_core.py`, `scripts/analysis/similar_players.py`, `tests/test_similar_players_core.py`, `scripts/analysis/README.md`, `docs/similar-players-prototype.md`, `docs/NEXT.md`.

## Risks and things I am unsure about
- The position label for old seasons was written later (single snapshot); not measured how often it differs.
- Pace not tested; clustered error used, no bootstrap.
- Peers' prior windows may cross into the previous season (not labeled in the prototype; the production design would label it).

## Review focus for Codex
Leakage in `add_priors` and `build_cases` (windows strictly before the game, target excluded), the peer-rule boundaries, and whether the clustered error is right.

## Open questions for the owner
Answered 2026-12-17 (widened bands, direction only beyond two clustered errors, no position label, 20-game line plus a labelled whole-season line); numbers for that rule and the production plan are at the end of `docs/similar-players-prototype.md`. Waiting for approval of the plan.

## Owner walkthrough
Nothing changes on screen. I tried the proposed way of finding "players like him" on three past seasons. As written it finds enough comparable games for only about 1 in 70 players, and for centers almost never. Loosening the match makes it work for most players, but then the answer is mostly chance and does not repeat from one season to the next for the same defense. So the page, if we build it, should show how many games it is based on and say "no clear difference" most of the time. The note lists four choices for you.
