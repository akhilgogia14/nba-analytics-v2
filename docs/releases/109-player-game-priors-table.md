# Release 109: gold `player_game_priors` (player-matchup assignment 02, production step 1)

Date: 2026-12-18
Branch / PR: feat/player-game-priors
Author: (Claude Code)

## What changed
- New gold table `player_game_priors` (PySpark "Python table", `scripts/gold_player_game_priors.py`): one row per played regular-season appearance, with what the player's previous 10 regular-season appearances say (starts, minutes, FGA per 36, three-point share, averages of points, made threes, FGA, 3PA, rebounds, assists) and how many of the 10 came from an earlier season. No position is used.
- 12 gates recomputed independently in plain SQL from silver `player_game` (`sql/gold/player_game_priors_gates.sql`), 3 warnings, registered in `scripts/silver_build.py`.
- Data dictionary entry (Documentation page), which touches `app/`, so merging also redeploys the app (no behaviour change).
- No new route or screen yet. Merging this PR means the next job run builds the table (gates run on the source first, so a bad result writes nothing). **The app has no access to it yet: the SELECT grant is a separate step, shown to the owner first.**

## Why
The "similar players" section (docs/similar-players-prototype.md, owner decisions 2026-12-17) needs each appearance's prior-10 profile. Gold is the only layer the app reads, and the prior windows must be built after filtering to regular-season games (the existing `player_game_log` windows mix game types and have no shot attempts).

## How to verify
- `.venv/bin/python -m pytest tests/test_gold_player_game_priors.py -q`: 20 pass. They cover a hand computation, playoff/did-not-play/0-minute rows ignored, windows reaching into the previous season, an empty three-point share (not zero), a scramble of the game and everything after it moving nothing (with a planted leak that is caught), agreement with the tested prototype module, the 12 gates clean and each firing on its own corruption, and the warnings query.
- Full Python suite: 269 pass. App: 320 pass, oxlint clean, build ok.
- Not yet run on real data: that is the job's first run (a dry run needs Databricks Connect). After it I will compare the row count and spot-check against `docs/similar-players-prototype.md` (the audit case, game 0022401175).

## Files added or changed
`scripts/gold_player_game_priors.py`, `sql/gold/player_game_priors_gates.sql`, `sql/gold/player_game_priors_warnings.sql`, `scripts/silver_build.py` (registry), `tests/test_gold_player_game_priors.py`, `app/src/lib/docs.ts` (dictionary).

## Risks and things I am unsure about
- Local Spark is 3.5 without ANSI quirks of Databricks 4.x; the job run is the final check. `try_divide` is used for both divisions.
- A null `pts` etc. on a played row would be skipped by the sum but still divided by 10; the gate recomputes the same way, so it would not notice. Silver has no such rows in recent seasons (checked for `fga`).
- The table will hold about 130,000 rows (all seasons in silver).

## Review focus for Codex
`WINDOW_END` and the window definition, the filter-before-window order, the earlier-season count, and the gate SQL being independent of the PySpark code.

## Open questions for the owner
Merging builds the table on the next job run. After that, may I grant the app identity SELECT on it (I will show the exact statement first)?

## Owner walkthrough
Nothing changes on screen. This adds one table behind the scenes: for every game a player has played, a short summary of his ten games before it (how often he starts, his minutes, how much he shoots, how many of those are threes, and his averages). The new "players like him against this defense" section will read it next. The Documentation page gains one entry for it.
