-- Oddities worth a look, not failures. Each row: warning name, row key, details (JSON).
-- Ten appearances with no shot attempts at all: the three-point share is empty, so the player cannot be matched on it.
SELECT 'no_shot_attempts_in_prior_10' AS warning, concat(person_id, '|', game_id) AS row_key,
       to_json(named_struct('prior_games', prior_games, 'date', cast(game_date AS STRING))) AS detail
FROM {T} WHERE prior_games = 10 AND prior_three_share IS NULL
UNION ALL
-- More than 45 days since the player's previous appearance in the same season (a long injury or absence): his prior 10 may be stale.
SELECT 'long_gap_since_previous_game', concat(person_id, '|', game_id),
       to_json(named_struct('days', gap, 'date', cast(game_date AS STRING)))
FROM (SELECT person_id, game_id, game_date, datediff(game_date, lag(game_date) OVER (PARTITION BY person_id, season ORDER BY game_date, game_id)) AS gap FROM {T})
WHERE gap > 45
UNION ALL
-- A minutes total over 60 (more than a game with two overtimes): probably a data slip.
SELECT 'minutes_over_60', concat(person_id, '|', game_id), to_json(named_struct('minutes', minutes))
FROM {T} WHERE minutes > 60
