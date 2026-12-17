// One player's history for the matchup view, as fixed SQL plus small pure helpers. One request gives everything the page's
// windows need (last 5, 10, 20 and the season average), so changing the window never asks the warehouse again. Regular season
// only, games the player PLAYED (a played game with zero points counts; a missed game is not a zero), strictly BEFORE a date.
// The schedule has no tip-off time, so "before the selected game" means an earlier calendar date.
// Tables: gold player_season_games and player_form, both already readable by the app identity.

const SEASON_TABLE = 'workspace.nba_v2_gold.player_season_games'
const FORM_TABLE = 'workspace.nba_v2_gold.player_form'

export const HISTORY_STATS = ['minutes', 'pts', 'fg3m', 'reb', 'ast']
// A season is at most 82 games, so 100 rows always hold the whole season before the date and any earlier games a window borrows.
export const HISTORY_LIMIT = 100

// An empty :before means no cutoff (every game on record).
export const HISTORY_SQL = `
  SELECT game_id, game_date, team_tricode, opponent_tricode, is_home, season_label, ${HISTORY_STATS.join(', ')}
  FROM ${SEASON_TABLE}
  WHERE person_id = :id AND game_type = 'regular-season' AND played
    AND (:before = '' OR game_date < CAST(nullif(:before, '') AS DATE))
  ORDER BY game_date DESC, game_id DESC
  LIMIT ${HISTORY_LIMIT}`

// The newest game date in the data (all players): what the page shows as "data through".
export const DATA_THROUGH_SQL = `
  SELECT max(game_date) FROM ${SEASON_TABLE} WHERE game_type = 'regular-season' AND played`

// Every player of the current season, for looking a player up without knowing the team.
export const ALL_PLAYERS_SQL = `
  SELECT person_id, player_name, team_tricode
  FROM ${FORM_TABLE}
  WHERE stat = 'pts' AND game_type = 'regular-season'
    AND last_season_label = (SELECT max(last_season_label) FROM ${FORM_TABLE} WHERE game_type = 'regular-season')
  ORDER BY player_name, person_id`

/** The season a date belongs to, '2026-27'. A season starts in October; August and later count toward the coming one. */
export function seasonLabelOf(date) {
  const m = /^(\d{4})-(\d{2})-\d{2}$/.exec(date ?? '')
  if (!m) return null
  const start = Number(m[2]) >= 8 ? Number(m[1]) : Number(m[1]) - 1
  return `${start}-${String((start + 1) % 100).padStart(2, '0')}`
}

const num = (v) => (v === null || v === undefined ? null : Number(v))

/**
 * Rows of HISTORY_SQL (newest first) and DATA_THROUGH_SQL -> { before, seasonLabel, dataThrough, games }. seasonLabel is the season
 * "this season" means: the one the cutoff date is in, or without a cutoff the one the data has reached, so a player who has not
 * played in it has no season average instead of last season's.
 */
export function mapHistory(rows, throughRows, before = '') {
  const dataThrough = throughRows[0]?.[0] ?? null
  return {
    before: before || null,
    seasonLabel: seasonLabelOf(before || dataThrough),
    dataThrough,
    games: rows.map((r) => ({
      id: r[0], date: r[1], team: r[2], opp: r[3], isHome: r[4] === true || r[4] === 'true', seasonLabel: r[5],
      stats: Object.fromEntries(HISTORY_STATS.map((s, i) => [s, num(r[6 + i])])),
    })),
  }
}

export const mapAllPlayers = (rows) => rows.map((r) => ({ id: r[0], name: r[1], team: r[2] }))
