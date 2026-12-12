-- Quality gates for gold ml_features. Each row: gate name, bad-row count (0 = pass).
-- The placeholder token is replaced by the table name, or by a WITH-clause alias, under test.
-- Everything is recomputed independently in plain SQL from gold player_game_log (the PySpark code is not reused):
-- the rows that should exist, the labels, and the last-10, season and baseline numbers.
-- Eligible rows = regular-season played player-games from season 2023 on (2022-23) that have at least 10 earlier such games.
WITH base AS (
  SELECT person_id, game_id, game_date, season, CAST(minutes AS DOUBLE) AS minutes, pts, reb, ast,
         row_number() OVER (PARTITION BY person_id ORDER BY game_date, game_id) AS rn
  FROM workspace.nba_v2_gold.player_game_log
  WHERE is_regular_season AND minutes IS NOT NULL AND pts IS NOT NULL AND reb IS NOT NULL AND ast IS NOT NULL),
r AS (
  SELECT person_id, game_id, game_date, season, rn, minutes, pts, reb, ast,
    avg(pts) OVER l10 AS l10_pts, avg(reb) OVER l10 AS l10_reb, avg(ast) OVER l10 AS l10_ast, avg(minutes) OVER l10 AS l10_min,
    avg(pts) OVER sea AS s_pts, avg(reb) OVER sea AS s_reb, avg(ast) OVER sea AS s_ast, avg(minutes) OVER sea AS s_min, count(*) OVER sea AS s_n
  FROM base
  WINDOW l10 AS (PARTITION BY person_id ORDER BY game_date, game_id ROWS BETWEEN 10 PRECEDING AND 1 PRECEDING),
         sea AS (PARTITION BY person_id, season ORDER BY game_date, game_id ROWS BETWEEN UNBOUNDED PRECEDING AND 1 PRECEDING)),
want AS (SELECT * FROM r WHERE season >= 2023 AND rn > 10)
SELECT 'key_not_unique' AS gate, count(*) - count(DISTINCT person_id, game_id) AS bad FROM {T}
UNION ALL SELECT 'key_has_null', count_if(person_id IS NULL OR game_id IS NULL) FROM {T}
UNION ALL SELECT 'row_count_differs_from_log', abs((SELECT count(*) FROM want) - (SELECT count(*) FROM {T}))
UNION ALL SELECT 'rows_missing_or_extra', (SELECT count(*) FROM want w LEFT ANTI JOIN {T} t ON t.person_id = w.person_id AND t.game_id = w.game_id)
  + (SELECT count(*) FROM {T} t LEFT ANTI JOIN want w ON t.person_id = w.person_id AND t.game_id = w.game_id)
UNION ALL SELECT 'label_differs_from_log', count(*) FROM {T} t JOIN want w ON t.person_id = w.person_id AND t.game_id = w.game_id
  WHERE NOT (t.label_pts <=> CAST(w.pts AS DOUBLE)) OR NOT (t.label_reb <=> CAST(w.reb AS DOUBLE)) OR NOT (t.label_ast <=> CAST(w.ast AS DOUBLE)) OR NOT (t.label_minutes <=> w.minutes)
UNION ALL SELECT 'last10_differs_from_recompute', count(*) FROM {T} t JOIN want w ON t.person_id = w.person_id AND t.game_id = w.game_id
  WHERE abs(t.pts_l10_mean - w.l10_pts) > 0.002 OR abs(t.reb_l10_mean - w.l10_reb) > 0.002 OR abs(t.ast_l10_mean - w.l10_ast) > 0.002 OR abs(t.minutes_l10_mean - w.l10_min) > 0.002
UNION ALL SELECT 'season_mean_differs_from_recompute', count(*) FROM {T} t JOIN want w ON t.person_id = w.person_id AND t.game_id = w.game_id
  WHERE NOT ((t.pts_season_mean IS NULL AND w.s_pts IS NULL) OR abs(t.pts_season_mean - w.s_pts) <= 0.002)
     OR NOT ((t.reb_season_mean IS NULL AND w.s_reb IS NULL) OR abs(t.reb_season_mean - w.s_reb) <= 0.002)
     OR NOT ((t.ast_season_mean IS NULL AND w.s_ast IS NULL) OR abs(t.ast_season_mean - w.s_ast) <= 0.002)
     OR NOT ((t.minutes_season_mean IS NULL AND w.s_min IS NULL) OR abs(t.minutes_season_mean - w.s_min) <= 0.002)
-- the baseline: half last-10 plus half season average (the last-10 alone before his first game of the season); minutes use the
-- weighted smoother from his 5th game of the season, so only points, rebounds and assists are recomputed here
UNION ALL SELECT 'baseline_differs_from_recompute', count(*) FROM {T} t JOIN want w ON t.person_id = w.person_id AND t.game_id = w.game_id
  WHERE abs(t.baseline_pts - coalesce(0.5 * w.l10_pts + 0.5 * w.s_pts, w.l10_pts)) > 0.003
     OR abs(t.baseline_reb - coalesce(0.5 * w.l10_reb + 0.5 * w.s_reb, w.l10_reb)) > 0.003
     OR abs(t.baseline_ast - coalesce(0.5 * w.l10_ast + 0.5 * w.s_ast, w.l10_ast)) > 0.003
UNION ALL SELECT 'season_games_wrong', count(*) FROM {T} t JOIN want w ON t.person_id = w.person_id AND t.game_id = w.game_id
  WHERE t.season_games <> w.s_n
UNION ALL SELECT 'rotation_flag_wrong', count_if(is_rotation IS NULL OR is_rotation <> (minutes_l10_mean >= 20)) FROM {T}
UNION ALL SELECT 'range_or_spread_invalid', count_if(pts_l10_p10 > pts_l10_p90 OR reb_l10_p10 > reb_l10_p90 OR ast_l10_p10 > ast_l10_p90 OR minutes_l10_p10 > minutes_l10_p90
  OR pts_l10_std < 0 OR reb_l10_std < 0 OR ast_l10_std < 0 OR minutes_l10_std < 0) FROM {T}
UNION ALL SELECT 'required_value_missing', count_if(label_pts IS NULL OR label_reb IS NULL OR label_ast IS NULL OR label_minutes IS NULL
  OR pts_l5_mean IS NULL OR pts_ew10 IS NULL OR pts_l10_std IS NULL OR minutes_ew10 IS NULL OR baseline_pts IS NULL OR baseline_reb IS NULL OR baseline_ast IS NULL
  OR baseline_minutes IS NULL OR minutes_trend IS NULL OR start_share_l10 IS NULL OR season_games IS NULL OR is_home IS NULL
  OR stint_game_number IS NULL OR opp_allowed_l10 IS NULL OR opp_margin_l10 IS NULL OR position IS NULL OR opponent_team_id IS NULL) FROM {T}
UNION ALL SELECT 'position_not_allowed', count_if(position NOT IN ('G', 'F', 'C', 'G-F', 'F-C', 'C-F', 'F-G', 'Not listed')) FROM {T}
UNION ALL SELECT 'rest_or_flags_impossible', count_if(days_rest < 0 OR opp_days_rest < 0 OR (is_b2b AND days_rest <> 0) OR (NOT is_b2b AND days_rest = 0) OR start_share_l10 < 0 OR start_share_l10 > 1) FROM {T}
