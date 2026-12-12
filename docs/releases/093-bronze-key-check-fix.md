# Release 093: bronze key check looks at the newest version only

Date: 2026-12-12
Branch / PR: fix/bronze-key-check-latest-version
Author: (Claude Code)

## What changed
- The bronze key check for snapshot ("append") tables now checks only the newest stored version of each file, not every old version.
- If the loader cannot read a bronze table's state (warehouse error, login problem), it now stops with that error. Before, it treated every file as new and failed later with a vague message.
- Two new tests cover both.

## Why
One old snapshot of the 2027 player-season file (loaded Nov 19, 12 players listed twice) failed the key check on every run after it. Bronze was marked failed, silver was never built, and the app showed no new games for three weeks, including the Cup games.

## How to verify
- `.venv/bin/python -m pytest -q`: 139 passed (`tests/test_bronze_load.py`: 28 passed).
- The new check run read-only on the real `player_season_stats` table: 50,112 rows, 50,112 distinct keys, 0 null keys.
- Before the change the same table failed with 198,504 rows against 198,492 distinct keys (manual run 48983800293 on Dec 12).

## Files added or changed
- `scripts/bronze_load.py`: key check restricted to the newest version per file; real errors no longer hidden.
- `tests/test_bronze_load.py`: tests for both.
- `docs/NEXT.md`: status note.

## Risks and things I am unsure about
- Old versions are no longer checked. They are history and silver reads the newest version, so I think this is right, but a bad old version now goes unnoticed.
- The "table not found" wording is matched as text (`TABLE_OR_VIEW_NOT_FOUND`); if Databricks changes it, a first load would stop with an error instead of creating the table.

## Review focus for Codex
The QUALIFY clause in `key_check_sql`, and the error text match in `bronze_state`.

## Open questions for the owner
- After merge, I re-run `daily-sync` and check the Cup games.

## Owner walkthrough
The nightly job loads data and then double-checks it. One of the checks was reading a bad copy from Nov 19 that is still stored, so it failed every time and nothing new reached the app. The check now only looks at the latest copy of each file, which is clean. Nothing in the app changes by itself; once this is merged and the job runs, the missing games should appear.
