-- Oddities worth a look, not failures. Each row: warning name, row key, details (JSON).
-- A player-season whose roster position is missing (shown as "Not listed"): the model sees it as its own group.
SELECT 'position_not_listed' AS warning, concat(person_id, '|', season) AS row_key,
       to_json(named_struct('player', first(player_name), 'rows', count(*))) AS detail
FROM {T} WHERE position = 'Not listed' GROUP BY person_id, season
UNION ALL
-- A minutes total over 60 (more than a game with two overtimes): probably a data slip.
SELECT 'label_minutes_over_60', concat(person_id, '|', game_id),
       to_json(named_struct('player', player_name, 'minutes', label_minutes))
FROM {T} WHERE label_minutes > 60
