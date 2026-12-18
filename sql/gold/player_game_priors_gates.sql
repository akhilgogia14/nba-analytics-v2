-- Quality gates for gold player_game_priors. Each row: gate name, bad-row count (0 = pass).
-- The placeholder token is replaced by the table name, or by a WITH-clause alias, under test.
-- Everything is recomputed independently in plain SQL from silver player_game (the PySpark code is not reused): the rows that should
-- exist, the actual results, and every prior-10 number. Eligible rows = played regular-season appearances with minutes > 0; the windows
-- are built AFTER that filter, so playoff, play-in and cup games can never be inside one.
WITH base AS (
  SELECT person_id, game_id, game_date, season, started, CAST(minutes AS DOUBLE) AS minutes, pts, fg3m, fga, fg3a, reb, ast,
         row_number() OVER (PARTITION BY person_id ORDER BY game_date, game_id) AS rn
  FROM workspace.nba_v2_silver.player_game
  WHERE season_type = 'regular-season' AND played AND minutes > 0 AND person_id IS NOT NULL AND game_id IS NOT NULL AND opponent_team_id IS NOT NULL),
firsts AS (
  SELECT *, min(rn) OVER (PARTITION BY person_id, season) AS season_first_rn FROM base),
r AS (
  SELECT person_id, game_id, game_date, season, started, minutes, pts, fg3m, fga, fg3a, reb, ast, rn,
    count(*) OVER l10 AS n10,
    sum(CASE WHEN started THEN 1 ELSE 0 END) OVER l10 AS st10,
    sum(minutes) OVER l10 AS m10, sum(pts) OVER l10 AS pts10, sum(fg3m) OVER l10 AS fg3m10, sum(fga) OVER l10 AS fga10,
    sum(fg3a) OVER l10 AS fg3a10, sum(reb) OVER l10 AS reb10, sum(ast) OVER l10 AS ast10,
    -- rows of the window from an earlier season: the window is rows rn-10 .. rn-1, and rows before this season's first row are earlier
    greatest(0, least(season_first_rn - 1, rn - 1) - greatest(rn - 10, 1) + 1) AS earlier10
  FROM firsts
  WINDOW l10 AS (PARTITION BY person_id ORDER BY game_date, game_id ROWS BETWEEN 10 PRECEDING AND 1 PRECEDING)),
want AS (SELECT * FROM r)
SELECT 'key_not_unique' AS gate, count(*) - count(DISTINCT person_id, game_id) AS bad FROM {T}
UNION ALL SELECT 'key_has_null', count_if(person_id IS NULL OR game_id IS NULL) FROM {T}
UNION ALL SELECT 'row_count_differs_from_silver', abs((SELECT count(*) FROM want) - (SELECT count(*) FROM {T}))
UNION ALL SELECT 'rows_missing_or_extra', (SELECT count(*) FROM want w LEFT ANTI JOIN {T} t ON t.person_id = w.person_id AND t.game_id = w.game_id)
  + (SELECT count(*) FROM {T} t LEFT ANTI JOIN want w ON t.person_id = w.person_id AND t.game_id = w.game_id)
UNION ALL SELECT 'actual_result_differs_from_silver', count(*) FROM {T} t JOIN want w ON t.person_id = w.person_id AND t.game_id = w.game_id
  WHERE NOT (t.minutes <=> w.minutes) OR NOT (t.pts <=> w.pts) OR NOT (t.fg3m <=> w.fg3m) OR NOT (t.fga <=> w.fga) OR NOT (t.fg3a <=> w.fg3a)
     OR NOT (t.reb <=> w.reb) OR NOT (t.ast <=> w.ast) OR NOT (t.started <=> coalesce(w.started, false))
UNION ALL SELECT 'prior_games_wrong', count(*) FROM {T} t JOIN want w ON t.person_id = w.person_id AND t.game_id = w.game_id
  WHERE t.prior_games <> w.n10
UNION ALL SELECT 'earlier_season_count_wrong', count(*) FROM {T} t JOIN want w ON t.person_id = w.person_id AND t.game_id = w.game_id
  WHERE t.prior_games_earlier_season <> w.earlier10
-- a row with fewer than 10 earlier appearances has no prior values; a row with 10 has all of them (the three-point share may be empty only when there were no attempts)
UNION ALL SELECT 'prior_values_missing_or_extra', count_if(
    (prior_games < 10 AND (prior_starts IS NOT NULL OR prior_minutes_avg IS NOT NULL OR prior_fga36 IS NOT NULL OR prior_three_share IS NOT NULL
        OR prior_avg_pts IS NOT NULL OR prior_avg_fg3m IS NOT NULL OR prior_avg_fga IS NOT NULL OR prior_avg_fg3a IS NOT NULL OR prior_avg_reb IS NOT NULL OR prior_avg_ast IS NOT NULL))
    OR (prior_games = 10 AND (prior_starts IS NULL OR prior_minutes_avg IS NULL OR prior_fga36 IS NULL OR prior_avg_pts IS NULL OR prior_avg_fg3m IS NULL
        OR prior_avg_fga IS NULL OR prior_avg_fg3a IS NULL OR prior_avg_reb IS NULL OR prior_avg_ast IS NULL))) FROM {T}
UNION ALL SELECT 'prior_averages_differ_from_recompute', count(*) FROM {T} t JOIN want w ON t.person_id = w.person_id AND t.game_id = w.game_id
  WHERE w.n10 = 10 AND (abs(t.prior_avg_pts - w.pts10 / 10) > 0.0001 OR abs(t.prior_avg_fg3m - w.fg3m10 / 10) > 0.0001 OR abs(t.prior_avg_fga - w.fga10 / 10) > 0.0001
     OR abs(t.prior_avg_fg3a - w.fg3a10 / 10) > 0.0001 OR abs(t.prior_avg_reb - w.reb10 / 10) > 0.0001 OR abs(t.prior_avg_ast - w.ast10 / 10) > 0.0001
     OR abs(t.prior_minutes_avg - w.m10 / 10) > 0.0001)
UNION ALL SELECT 'prior_profile_differs_from_recompute', count(*) FROM {T} t JOIN want w ON t.person_id = w.person_id AND t.game_id = w.game_id
  WHERE w.n10 = 10 AND (t.prior_starts <> w.st10 OR abs(t.prior_fga36 - 36 * w.fga10 / w.m10) > 0.0001
     OR NOT ((t.prior_three_share IS NULL AND w.fga10 = 0) OR abs(t.prior_three_share - w.fg3a10 / w.fga10) <= 0.0001))
UNION ALL SELECT 'prior_value_out_of_range', count_if(prior_starts < 0 OR prior_starts > 10 OR prior_three_share < 0 OR prior_three_share > 1 OR prior_fga36 < 0
  OR prior_minutes_avg <= 0 OR prior_games < 0 OR prior_games > 10 OR prior_games_earlier_season < 0 OR prior_games_earlier_season > prior_games) FROM {T}
UNION ALL SELECT 'required_value_missing', count_if(game_date IS NULL OR season IS NULL OR team_id IS NULL OR opponent_team_id IS NULL OR is_home IS NULL OR minutes IS NULL OR pts IS NULL
  OR fga IS NULL OR fg3a IS NULL OR fg3m IS NULL OR reb IS NULL OR ast IS NULL OR started IS NULL OR prior_games IS NULL) FROM {T}
