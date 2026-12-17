# Release 106: one player history request (player-matchup assignment 01, part 2 of 3)

Date: 2026-12-16
Branch / PR: feat/player-history
Author: (Claude Code)

## What changed
- `GET /api/players/:id/history?before=YYYY-MM-DD`: the player's regular-season games played before that date (without it, all), newest first, up to 100, with the season that date is in and the date the data runs through.
- `GET /api/players`: every player of this season with their team, for search without picking a team.
- `app/src/lib/history.ts`: last 5 / 10 / 20 against the season average, with game counts, dates, games borrowed from an earlier season and season games outside the window.
- No screen changes. No new tables or permissions.

## Data definitions
- Played games only; a played zero counts; a missed game is not a zero.
- "Before" is an earlier calendar date: the schedule has no tip-off time.
- "This season" is the season the cutoff date is in (August on counts toward the coming season), so a player with no games yet has no season average, not last season's.
- The season average includes the recent games that belong to it.

## How to verify
- `cd app && npm test`: 314 pass (5 new in `tests/history.test.mjs`); `npx oxlint` clean; `npm run build` succeeds.
- Against live data (2026-12-16): the route's numbers equal separate SQL on silver `player_game` for four players (most games, traded this season, a rookie, Devin Carter) at three cutoffs (none, 2026-03-01, 2026-10-20) and windows 5, 10, 20: largest gap 0.000000, no game on or after the cutoff, no duplicates. 498 players listed, all ids unique.

## Limits
- Past dates are filtered by game date only. The tables are rewritten daily, so stats as they read before a later correction cannot be rebuilt.
- With no cutoff and a long career, the oldest games beyond 100 are not returned; no window needs them.
- Playoffs are not in this history.

## Files added or changed
New: `app/server/historyQueries.mjs`, `app/src/lib/history.ts`, `app/tests/history.test.mjs`. Changed: `app/server/index.mjs`, `app/src/api.ts`.

## Review focus for Codex
The cutoff and "this season" rules.

## Open questions for the owner
None for this part.

## Owner walkthrough
Nothing looks different yet. This is the plumbing for the new main view: one question to the database that returns a player's past games, from which the screen can work out the last 5, 10 or 20 games and the season average without asking again. I checked its numbers against a separate calculation and they match exactly. Part 3 puts it on screen.
