-- Quality gates for gold predictions (the append-only prediction log). Each row: gate name, bad-row count (0 = pass).
-- The placeholder token is replaced by the table name, or by a WITH-clause alias, under test.
-- The log can never be repaired (it is append-only), so a gate must not be able to fail forever on an old row:
-- gates on every row check only things that were true when the row was written; anything that depends on today's
-- data (the slate, the stats) is checked on the NEWEST batch only (made_at = the latest made_at).
SELECT 'key_not_unique' AS gate, count(*) - count(DISTINCT person_id, game_id, stat, model_version, made_at) AS bad FROM {T}
UNION ALL SELECT 'key_has_null', count_if(person_id IS NULL OR game_id IS NULL OR stat IS NULL OR model_version IS NULL OR made_at IS NULL) FROM {T}
UNION ALL SELECT 'stat_or_game_type_wrong', count_if(stat NOT IN ('pts', 'reb', 'ast', 'minutes') OR game_type IS NULL OR game_type <> 'regular-season') FROM {T}
UNION ALL SELECT 'prediction_or_range_invalid', count_if(pred IS NULL OR pred < 0 OR p10 IS NULL OR p90 IS NULL OR p10 < 0 OR p10 > p90) FROM {T}
UNION ALL SELECT 'fields_missing_or_not_rotation', count_if(l10_minutes IS NULL OR l10_minutes < 20 OR team_id IS NULL OR opponent_team_id IS NULL
  OR team_id = opponent_team_id OR game_date IS NULL OR is_home IS NULL OR data_through IS NULL OR player_name IS NULL) FROM {T}
-- the whole point of the log: a version made at or after a known tip-off is not a prediction
UNION ALL SELECT 'made_at_not_before_tipoff', count_if(tipoff_utc IS NOT NULL AND made_at >= tipoff_utc) FROM {T}
-- with no known tip-off, the version must have been made on an earlier Eastern-time day than the game
UNION ALL SELECT 'no_tipoff_and_not_a_day_ahead', count_if(tipoff_utc IS NULL AND to_date(from_utc_timestamp(made_at, 'America/New_York')) >= game_date) FROM {T}
UNION ALL SELECT 'data_through_not_before_game_date', count_if(data_through >= game_date) FROM {T}
-- newest batch only: the game is on the slate, not final, and the player's team and opponent match it
UNION ALL SELECT 'latest_batch_game_not_on_slate', count(*) FROM {T} t
  LEFT JOIN workspace.nba_v2_gold.game_slate s ON s.game_id = t.game_id
  WHERE t.made_at = (SELECT max(made_at) FROM {T})
    AND (s.game_id IS NULL OR s.is_final OR NOT (t.game_date <=> s.game_date)
         OR NOT ((t.is_home AND t.team_id = s.home_team_id AND t.opponent_team_id = s.away_team_id)
              OR (NOT t.is_home AND t.team_id = s.away_team_id AND t.opponent_team_id = s.home_team_id)))
-- newest batch only: points, rebounds and assists recomputed from player_season_games alone (half his last 10 played
-- regular-season games, half this season's average; the last 10 alone if he has no game this season). Not the PySpark code.
UNION ALL SELECT 'latest_batch_blend_differs_from_recompute', count(*) FROM (
  SELECT t.pred, 0.5 * r.l10 + 0.5 * coalesce(r.seas, r.l10) AS expected
  FROM (SELECT * FROM {T} WHERE made_at = (SELECT max(made_at) FROM {T}) AND stat IN ('pts', 'reb', 'ast')) t
  JOIN (
    SELECT person_id, stat, avg(CASE WHEN rn <= 10 THEN v END) AS l10,
           avg(CASE WHEN season = (SELECT max(season) FROM workspace.nba_v2_gold.player_season_games WHERE played) THEN v END) AS seas
    FROM (
      SELECT person_id, season, stat, v, row_number() OVER (PARTITION BY person_id, stat ORDER BY game_date DESC, game_id DESC) AS rn
      FROM (
        SELECT person_id, game_id, game_date, season, stack(3, 'pts', CAST(pts AS DOUBLE), 'reb', CAST(reb AS DOUBLE), 'ast', CAST(ast AS DOUBLE)) AS (stat, v)
        FROM workspace.nba_v2_gold.player_season_games
        WHERE game_type = 'regular-season' AND played
          AND game_date <= (SELECT max(data_through) FROM {T} WHERE made_at = (SELECT max(made_at) FROM {T}))))
    GROUP BY person_id, stat) r
  ON r.person_id = t.person_id AND r.stat = t.stat)
WHERE abs(pred - expected) > 0.01
