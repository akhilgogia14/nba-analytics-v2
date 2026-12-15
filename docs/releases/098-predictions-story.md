# Release 098: Predictions page tells the story, with game filters

Date: 2026-12-15
Branch / PR: feat/predictions-story
Author: (Claude Code)

## What changed
- A headline sentence above the tiles, for example "Jalen Brunson: about 25 points, 3 rebounds, 6 assists in about 36 minutes.", and a form line only when his last-10 points are at least 10% (and 1 point) above or below his season average.
- A confidence word on every tile: steady (typical miss under 25% of the baseline), moderate (up to 50%), swingy (over 50%), or limited history (under 5 games).
- Tiles shade warm or cool when the games shown are at least 10% (and half a unit) above or below his season average, with the number written out ("cold -4.2 vs season") so colour is never the only signal.
- Two filters: Games (Total, Last 3, Last 5, Last 10) and Where (All games, Home, Away). Home or away is applied first, then the count. The default (Last 10, All games) shows exactly what the page showed before.
- The long baseline explanation under the tiles is now two sentences; the full version stays in "All the numbers".

## Why
The page had the numbers but did not say what they add up to. shotskyline.com (a public NBA site the owner liked) leads each screen with a headline and a plain-words reading; this borrows that, keeping our own numbers and our honest ranges.

## How to verify
- `cd app && npm test`: 296 pass (281 before, 15 new in `tests/outlookFilters.test.mjs`).
- `npm run build` and `npm run lint` clean.
- Run against real data locally and looked at in Chrome (Jalen Brunson): baseline stayed 24.9 for Points under "Last 5 + Away" while the range, average, dots and shading changed (Points 13 to 27, avg 21.4, "cold -4.2 vs season"); rows read "Last 5 away", "Season away", "vs NOP away".

## Files added or changed
- `app/src/lib/outlookFilters.ts` (new): filter logic and the wording rules (confidence, headline, form line, trend). Pure code, unit-tested.
- `app/src/components/OutlookFilters.tsx` (new): the two rows of filter pills.
- `app/src/components/OutlookHeadline.tsx`: headline, filters slot, confidence word, caption, shading.
- `app/src/components/OutlookTable.tsx`, `OutlookCharts.tsx`: rows and dots follow the filters; the baseline never does.
- `app/src/lib/outlookChart.ts`: chart layout can take the unfiltered games for the baseline line.
- `app/src/PredictionsPage.tsx`: holds the filter choice and passes both sets of games down.
- `app/tests/outlookFilters.test.mjs` (new), docs (`NEXT.md`, `ml-roadmap.md`).

## Risks and things I am unsure about
- The filter choice is not saved in the page address (a link opens on the default). The address helpers rebuild the address from team, player and opponent only; adding it is a small follow-up.
- The click-a-tile panel ("games behind the baseline") deliberately stays on the unfiltered games, because it explains the baseline.
- The thresholds (25%, 50%, 10%, 5 games) are my choices, not back-tested; they are named constants in `outlookFilters.ts`.
- Only the Predictions page was checked in a browser, at desktop width. Phone width was not checked (the pills wrap, but I did not look).

## Review focus for Codex
The home-or-away-before-count order; that nothing but `baselineFor(views, ...)` feeds a baseline; the pool for "Last N" (his last 10 plus this season, de-duplicated).

## Open questions for the owner
- Should the filter choice live in the address? Do you want phone width checked now or in the mobile pass?

## Owner walkthrough
Open Predictions and pick a player. Above the tiles there is now one sentence saying what to expect, and, if he is running hot or cold, a second line saying so. Two rows of buttons let you choose how many games to look at (Total is the whole season) and whether to look at home games, away games or all. The big number on each tile is the baseline and never moves; what moves is the line under it ("Last 5 away: 13 to 27, avg 21.4"), the shading, and the dots in the charts further down. The word under each big number (steady, moderate, swingy) tells you how much to trust it: steady stats such as minutes rarely miss by much, swingy ones such as rebounds and blocks often do. Nothing here changes any data or the model.
