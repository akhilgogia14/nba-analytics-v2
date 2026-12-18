# Similar players against a defense: prototype findings (2026-12-17)

Assignment 02 of `docs/reviews/player-matchup/`. Read-only research on **tuning seasons only** (regular seasons up to 2024-25; 2021-22 is read only to fill the first prior-10 windows; the 2025-26 final test window is never read). Code: `scripts/analysis/similar_players_core.py` (arithmetic, tested in `tests/test_similar_players_core.py`) and `scripts/analysis/similar_players.py` (the study). Nothing is written to Databricks, and no screen is changed.

## What was built
- For every regular-season appearance: the player's **previous 10 regular-season appearances** (playoffs, play-in and cup games are filtered out first, not mixed in) give a baseline average per stat and a profile (starts of 10, minutes, FGA per 36 from sums, three-point attempt share from sums). The game itself is never in its own window.
- A **case** is one target appearance against a defense. Candidates are that defense's last 20 completed regular-season games of the same season, strictly before the game. Peers are candidates, other than the target, whose own prior-10 profile matches the target's by the proposed rule. The answer is the mean of (actual minus the peer's own prior-10 average) over peer player-games, each counting once, with a game-clustered error.
- A missing value drops that pair for that stat only and lowers that stat's count. An empty peer group gives "no value", never zero. The headline minimum (15 player-games, 8 players, 8 games) is a separate function from the arithmetic.
- Tests (9, all passing) cover: the brief's example (18 vs 22 and 28 vs 30 gives exactly -3.0), the minimum rule apart from the arithmetic, every filter's boundary, no leakage (changing a game's outcome or any later game leaves earlier comparisons and that game's own peer list unchanged), the 20-game window, missing values, and that the fast code path equals the readable one.
- **Hand audit** (game 0022401175, 2025-04-11, a starting guard, FGA/36 17.5, 44% three-point share): 17 peer player-games from 15 players over 13 games. Mean points change -3.74, clustered error 1.65, against -0.78 for everyone on the same dates. Recomputed from `silver.player_game` with independent SQL (window of 10 earlier games per peer, each with 10 games): mean -3.7412, identical.

## Results (69,186 target appearances, 2022-23 to 2024-25)

**1. The proposed rule almost never reaches the headline minimum: 1.5% of cases.**
| Target type | Share of cases that pass | Typical peer player-games |
|---|---|---|
| High-volume guard | 6.6% | 7 |
| Other guard | 3.5% | 5 |
| Perimeter shooter | 1.5% | 4 |
| Wing / forward | 0.6% | 4 |
| Low-minute player | 0.2% | 2 |
| Center | 0.0% | 1 |

What limits it (share passing when one part is loosened): without the three-point-share filter 21.5%; without the FGA/36 filter 11.8%; without the minutes filter 16.2%; a 40-game window 15.1%; the whole season so far 24.8%; all three profile bands widened (8 minutes, 6 FGA/36, 25 points) 35.0%; widened bands plus the whole season so far **61.9%** (centers 28.9%, low-minute 52.5%). The rule is several narrow filters stacked on about 13 relevant appearances per game, so there are only a handful of candidates. Using no position at all (role and profile only) passes 26.1% of the proposed rule, so position is a major limiter, mostly for bigs.

**2. When there is enough sample, most of the answer is chance.** Widened rule, 42,832 qualifying cases: the peer mean change has a spread (sd) of 1.27 points; the chance noise in one such mean (clustered by game) is 1.03. Only 10.9% are more than two clustered errors from zero (5% expected from chance alone). For the proposed rule (1,062 cases) the figures are 2.04 and 1.71, 11.7%.

**3. The part specific to a defense does not repeat.** Peers' change minus everyone's change against the same defense on the same dates, defense-season to the next season (about 60 pairs per group, standard error about 0.13): guard bench +0.32, forward starter +0.16, forward bench +0.04, guard starter -0.06. This is the same finding as `docs/defense-stability.md` (position-specific parts repeat about zero). The first-half vs second-half correlations of about +0.8 shown by the script are **mechanical** (a whole-season window means second-half cases contain the first half's games), so they are not evidence; the script prints them with that caveat.

**4. It barely carries to the target's own next result.** Correlation between the peer change and the target's own change is +0.06 to +0.08, about 0.3 points of change per point of peer change. Descriptive only (cases overlap).

**5. Sensitivity.** Outliers matter: mean and median differ by more than 1 point in 33% to 47% of cases. Repeated players do not dominate (no case has one player over 40% of rows); leaving out the most influential player moves the mean by a median of 0.5 points (widened rule) to 1.0 (proposed), about half the chance noise. Home/away makes no difference to coverage and league-wide changes are +0.05 / -0.05. Minutes band 3 instead of 5 drops the proposed rule's coverage to 0.1%. **Pace is not tested** (not in the silver player table). The league-wide change against a player's own prior 10 is not zero: starters -0.19, bench +0.24, so peers must be read against the same defense's overall change, not against zero.

**6. Positions.** About 7.7% of appearances have no listed position. The position table holds one roster snapshot loaded 2026-11-10 for each of the seasons 2022-2026, so a historical comparison uses a label written later. I have not measured how often it differs from the label at the time. Role-and-profile-only comparison is a workable fallback (26% pass under the proposed rule).

## What this means
- The proposed first rule cannot support a headline on most players, as written. Showing "Too few comparable games" for 98% of players would be honest but not useful.
- A widened rule reaches most players, but then the result is mostly chance and does not repeat for a defense. Presented as a plain descriptive line ("players like him scored 1.2 below their recent average in 17 games against DEN") it is true, but readers will take it as a defensive trait, which the data does not support.
- So the page should show the sample and the uncertainty with the number, and should say **"no clear difference"** unless the difference is more than two clustered errors from zero, and should say it describes the past 20 games only.

## Decisions for the owner (answered 2026-12-17, see the next section)
1. **Which peer rule?** (a) keep the proposed rule and accept "Too few comparable games" for most players; (b) widened bands plus the whole season so far (my recommendation: 8 minutes, 6 FGA/36, 25 points of three-point share, same role, same position family; disclosed on the page and stated as a starting choice); (c) drop the filters and compare all same-role players (simplest, coverage highest, least "similar").
2. **Headline wording.** Direction ("below", "above") only beyond two clustered errors; otherwise "No clear difference". Agree?
3. **Position policy.** Use the roster label for the season when there is one (disclosed as a label written after the fact), role-and-profile only when none. Or role-and-profile only everywhere? (Centers are the weak spot either way: 29% under the widened rule.)
4. **Tuning limits.** Should the whole-season window be shown as a clearly labeled broader comparison next to the 20-game one, as the brief allows?

## Not done here
- Shot-location (rim share) dimension: waits for assignment 03.
- Pace and venue-matched sensitivity; whole-game resampling beyond the clustered error (the clustered error was used for all 69,186 cases; a bootstrap was not run).
- No production table, route or screen: the brief says prototype first, and the production design depends on decision 1.

## Owner decisions (2026-12-17) and the numbers for the rule as decided
1. **Peer rule:** widened bands. Same usual role (started at least 5 of the prior 10), within 8 minutes, 6 FGA per 36 and 25 points of three-point attempt share, each from the prior 10 appearances only.
2. **Headline wording:** a direction ("above", "below") only when the change is more than two clustered errors from zero; otherwise "No clear difference". Below the minimum (15 player-games, 8 players, 8 games): "Too few comparable games".
3. **Position:** **no position label is used.** Role and profile only, everywhere. This also removes the use of a roster label written after the fact.
4. **Windows:** two lines are shown: the opponent's **last 20 games** (the default) and, labelled as broader, the **whole season so far**. Each line applies the minimum and the two-error rule on its own. (My reading of "sure": the 20-game line is not replaced by the broader one.)

Results on tuning seasons (74,716 target appearances, `scripts/analysis/similar_players.py`, "DECIDED RULE"):

| | Last 20 games | Whole season so far |
|---|---|---|
| Meets the minimum | 74.6% | 83.7% |
| Typical peer player-games / players / games | 30 / 26 / 16 | 55 / 42 / 30 |
| Meets the minimum: high-volume / low-minute / perimeter shooter / other | 80% / 67% / 79% / 74% | 86% / 81% / 85% / 84% |
| Would say a direction (of all cases) | 8.8% | 12.2% |
| Peer mean change: sd vs chance noise | 1.28 vs 1.02 | 1.05 vs 0.77 |
| Defense-specific part, season to next season (bench / starter, about 60 pairs, standard error 0.13) | +0.33 / +0.16 | +0.28 / +0.16 |
| Correlation with the target's own next change | +0.07 | +0.07 |

Reading it: coverage is now good for every profile type (centers can no longer be singled out because no position is used). Most matchups will read "No clear difference", which is the honest result: about 9% to 12% show a direction, against about 5% expected from chance alone. The repeat from season to season is weakly positive (up to about 2.5 standard errors for bench players, near zero for starters), a bit better than the position-based version but not enough to call it a defensive trait. The page should say it describes what happened, not what will happen. The league-wide change against a player's own prior 10 is -0.20 for starters and +0.22 for bench, so the page also shows the change for everyone else against the same defense on the same dates.

## Production plan (for the owner's approval; nothing built yet)
- **One new gold table** `player_game_priors` (PySpark "Python table", `scripts/gold_player_game_priors.py`): one row per played regular-season appearance, key (game_id, person_id), with the prior-10 profile and baselines built after filtering to regular-season games (starts of the 10, minutes, FGA/36, three-point share, prior-10 averages of points, made threes, FGA, 3PA, minutes, assists, rebounds, and how many of the 10 came from an earlier season). Gates: unique key, no future games in a window, regular season only, counts match an independent SQL recomputation; warnings and corrupted-copy checks as for every gold table. This is a live table change and a new grant for the app, so it **needs the owner's separate approval** when I get there.
- **One new read-only app route** (`/api/players/:id/similar?opp=&before=&window=`) running the peer rule against that table in SQL, returning the peer list with selection reasons, counts, means, the clustered error and the everyone-else comparison.
- **One new section on the Players view** (the space assignment 01 reserved): the two lines, and the peer list behind a "Show the peers" button.
