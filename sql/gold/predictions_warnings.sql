-- Oddities worth a look, not failures. Each row: warning name, row key, details (JSON).
-- A prediction outside his own last-10 10th to 90th range: the blend with his season average can land outside it.
SELECT 'prediction_outside_range' AS warning, concat(person_id, '|', game_id, '|', stat) AS row_key,
       to_json(named_struct('pred', pred, 'p10', p10, 'p90', p90, 'player', player_name)) AS detail
FROM {T}
WHERE made_at = (SELECT max(made_at) FROM {T}) AND (pred < p10 OR pred > p90)
UNION ALL
-- A game that was moved after a version was logged for it (the log keeps the old date).
SELECT 'game_moved_after_prediction', concat(t.game_id, '|', t.person_id),
       to_json(named_struct('logged_date', CAST(t.game_date AS STRING), 'slate_date', CAST(s.game_date AS STRING)))
FROM (SELECT DISTINCT game_id, person_id, game_date FROM {T}) t
JOIN workspace.nba_v2_gold.game_slate s ON s.game_id = t.game_id
WHERE NOT (t.game_date <=> s.game_date)
