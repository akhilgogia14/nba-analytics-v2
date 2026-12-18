# Release 107: the new Players view, "how has this player been doing?" (player-matchup assignment 01, part 3 of 3)

Date: 2026-12-16
Branch / PR: feat/player-main-view
Author: (Claude Code)

## What changed
- The Players overview now shows: a player search (no team needed), the player, team, matchup and data date; one or two sentences; and a five-row table (points, minutes, threes, rebounds, assists) with the recent average, season average and signed difference. Last 5 / 10 / 20, default 10, with game count and dates.
- "Show the games and the calculation" lists the games used and states the rule.
- Without a selected game the page shows the team's next game. Numbers use only games before the matchup's date.
- Everything the page showed before (ranges, box scores, season chart, meetings, combined stats, playoffs toggle) is under "Show details", loaded only when opened.
- Team and player dropdowns are behind "Browse by team".
- One new read-only route, `/api/teams/:team/next-game`, on `game_context`. No new tables or permissions.

## Data definitions
- "Above" or "below" the season average is said only with at least 5 games in the window, 5 season games, and 5 season games outside the window, and a gap of at least 1.0 point or 2.0 minutes; otherwise "about the same", or a stated reason for no verdict. These cut-offs are a starting choice, not a statistical test.
- The season average includes this season's games in the window. Borrowed earlier-season games are counted and marked.
- A selected game counts when the player's team plays in it, or when it is over (numbers as of that day).
- With no selected game, an opponent picked by hand is labelled "Comparison" next to the real next game.

## How to verify
- `cd app && npm test`: 320 pass; `npx oxlint` clean; `npm run build` succeeds.
- Chrome against live data (2026-12-16): default player, Last 20 and its games, keyboard-only search ("doncic" + Enter), a finished game (only earlier games used), a slow answer arriving after switching player (ignored), a failed matchup request (form still shows), details with box scores, playoffs and an opponent, browse by team, 375px and 250px widths with no side scroll.

## Acceptance tests from the brief not met or only partly
- Not tried with a first-time user.
- DNP, rookie, trade and season crossover are covered by the query, unit tests and the live checks of release 106, not all re-checked on screen. "No scheduled game" is unit-tested only (every team has one now).
- Enlarged text was checked as page zoom, not the browser's text-size setting (sizes are in pixels).
- Numbers for a past date cannot reflect stats as they read before later corrections.

## Steps to the answers, from Today's games
- Before: roster, player, then "Recent form" (3 clicks), with no statement of a change.
- After: roster, player (2 clicks); the answer is on screen. The second question (similar players) is not answered yet.

## Limits
- A player who was only in last season's playoffs and is on no current roster can no longer be reached in playoffs mode.

## Files added or changed
New: `components/PlayerDetails.tsx` (the old page's content), `PlayerSearch.tsx`, `RecentForm.tsx`. Changed: `App.tsx` (rewritten), `lib/history.ts`, `lib/selection.ts`, `api.ts`, `server/index.mjs`, `tests/history.test.mjs`.

## Review focus for Codex
The verdict rules in `history.ts` and which date the history stops before (`matchupFor`).

## Open questions for the owner
1. Are the cut-offs right (1 point, 2 minutes, 5 games)?

## Owner walkthrough
Open Players. At the top you can type any player's name. Under the name you see the next game (or the one you picked from Today's games) and how fresh the data is. The box below answers one question in a sentence, for example "22.8 points a game over the last 10 games, 2.5 below the season average of 25.3", with a small table. Tap Last 5 or Last 20 to change how far back it looks, or open the list of games behind the numbers. All the charts you had before are one tap away under "Show details". Early in a season the page will often decline to say "up" or "down", on purpose: the recent games are most of the season, so there is nothing to compare them with.
