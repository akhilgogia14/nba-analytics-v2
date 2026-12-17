# Release 105: the chosen player and game stay chosen (player-matchup assignment 01, part 1 of 3)

Date: 2026-12-16
Branch / PR: feat/keep-selection
Author: (Claude Code)

(104 is the gradient boosting note on the open PR #130.)

## What changed
- The page link now carries the selected game (`game=`) beside the team, player and opponent, and every page passes them on: Today's games, Teams, roster, Players (both tabs), Predictions, Picks.
- A player named in a link is never swapped for another. Before, a player missing from the team's list was silently replaced by the first name on it. Now the page moves to the player's current team and says so, or asks you to choose.
- A "Selected game" box on Players and Predictions, with "Clear game". It says when the team is not in that game or you are comparing another opponent. With a game selected, the other team is the opponent unless you pick one.
- Predictions and Advanced stats forecast or describe the next game only; if the selected game is a later one they say so and offer "Select the next game instead".
- Choosing a different team yourself lets the old player and game go.
- One new read-only route, `/api/game/:gameId`, on `game_slate`, which the app can already read. No new tables or permissions.

## Why
Assignment 01 of `docs/reviews/player-matchup/`: a fan picks a player and a game once.

## How to verify
- `cd app && npm test`: 309 pass (6 new in `tests/selection.test.mjs`; two old expectations updated because the player now rides on the Teams and Today pages too). `npx oxlint` clean; `npm run build` succeeds.
- Checked in Chrome against live data (2026-12-16): Today's games, roster, a fifth-on-the-list player, Predictions, Back and reload keep the player and game; a link with the wrong team moved to the right one with a notice; an unknown player id shows "Choose a player"; a later game shows the warning; "Select the next game instead" works; changing team drops the old player and game; 375px width has no sideways scroll.

## Decisions
- The link still carries the team (the plan said player and game only): existing links and the Teams page use it. A wrong team in a link is corrected from the player.
- The team and player pages restart from the address when a link or Back changes it.

## Risks and things not checked
- Playoffs: a selected playoff game switches the page to playoff numbers; there is no playoff game this season to try it on.
- Keyboard-only use and enlarged text were not tested (the new controls are ordinary buttons).
- Only this season's schedule is known, so a game from an earlier season cannot be selected.
- The Documentation link drops the selection; Back restores it.
- With a game selected, the Players cards still open on meetings with that opponent, not recent form. Part 3 changes this.

## Files added or changed
New: `app/src/lib/selection.ts`, `useSelectedGame.ts`, `useMovedPlayer.ts`, `app/src/components/SelectedGame.tsx`, `app/tests/selection.test.mjs`. Changed: `lib/pages.ts`, `api.ts`, the player, Teams, Today and Predictions pages, `PageSwitch`, `TeamTabs`, `TeamRoster`, `Root.tsx`, `server/index.mjs`, `server/slateQueries.mjs`, two tests.

## Review focus for Codex
The link rules in `pages.ts` (`carried`, `rememberedHash`) and the moved-player lookup.

## Open questions for the owner
None for this part.

## Owner walkthrough
On Today's games, open a team's roster and click any player. Their page now shows a "Selected game" box naming the matchup, and that player and game stay put as you move between pages, go Back or refresh. You can copy the address and send it to someone; they land on the same player and game. If a player has been traded since a link was made, the page follows the player and tells you. It will never show you a different player than the one you picked. `selection.ts` holds those rules, and `SelectedGame.tsx` draws the box.
