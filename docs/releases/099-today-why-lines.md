# Release 099: "Why" line on Today's games

Date: 2026-12-15
Branch / PR: feat/today-why-lines
Author: (Claude Code)

## What changed
- Each game that has not been played now has one plain sentence under it about how the two teams' scoring lines up. Example: "Offense vs defense. The Spurs' offense ranks 4th of 30 (117.2 a game); the Cavaliers' defense ranks 26th (allows 117.9)."
- It picks the side with the biggest edge: how many places better one team's scoring offense ranks than the defense it meets. A gap of 8 places or more is labelled "Offense vs defense." Smaller gaps are labelled "Balanced scoring matchup." and show the larger of the two.
- Finished games show no line (the score already tells the story). A team with fewer than 5 games is left out of the ranking, and a game involving it shows no line.

## Why
Owner request 2026-12-15, after looking at shotskyline.com: a reason beside each number, not just a list of teams. This is the first half of "items 4 and 5"; the second half (top players' forecast lines on each card) needs a database permission and is not in this PR.

## How to verify
- `cd app && npm test`: 303 pass (296 before, 7 new in `tests/slate.test.mjs`). Build and lint clean.
- Ran against real data and read in Chrome: Spurs at Cavaliers and Nuggets at Trail Blazers (the Dec 15 games). Ranks agree with the "scores / allows" numbers already printed on each card.

## Files added or changed
- `app/src/lib/slate.ts`: `whyLine`, `nickname` and the two thresholds (`WHY_MIN_GAMES` 5, `WHY_NOTABLE_GAP` 8). Pure code.
- `app/src/TodayPage.tsx`: draws the line at the bottom of each unplayed game's card.
- `app/tests/slate.test.mjs`: ranks, home or away, balanced, finished game, too few games, ties, wording.
- `docs/NEXT.md`.

## Risks and things I am unsure about
- Ranks use each team's season averages as they stand, so early in a season they move a lot (hence the 5-game minimum). Averages are not adjusted for opponent strength or pace.
- The rank is "of N teams that have enough games", so the denominator can be below 30 early on, and is 16 or fewer in the playoffs.
- The 8-place threshold is my choice, not tested against anything.
- Facts only: the sentence never says who will win. A test checks that no win, pick, odds or "will" wording appears.
- Checked at desktop width only; the sentence wraps like the rest of the card.

## Review focus for Codex
The rank maths (ties share the better place, teams with too few games excluded from the count) and that a finished game never gets a line.

## Open questions for the owner
- Do you want the same sentence for finished games ("they scored X against a Y average")?

## Owner walkthrough
Open Today's games. Under each game that has not been played, below the team rows, there is now one sentence in grey with a bold start. It says which team's offense has the best chance to do damage against the other team's defense, using where each ranks in the league this season (1st is best; for a defense, 1st means it allows the fewest points). It is a description of the season so far, not a forecast. Games already played look as before.
