import assert from 'node:assert/strict'
import test from 'node:test'
import { ALL_PLAYERS_SQL, DATA_THROUGH_SQL, HISTORY_LIMIT, HISTORY_SQL, mapAllPlayers, mapHistory, seasonLabelOf } from '../server/historyQueries.mjs'
import { HISTORY_ORDER, WINDOWS, summarize } from '../src/lib/history.ts'

// newest first; day counts down so dates stay in order
const game = (i, season, pts, over = {}) => ({
  id: `g${i}`, date: `${season === '2026-27' ? '2026-12' : '2026-03'}-${String(28 - (i % 27)).padStart(2, '0')}`, team: 'NYK', opp: 'BOS', isHome: true, seasonLabel: season,
  stats: { minutes: 30, pts, fg3m: 2, reb: 5, ast: 4, ...over },
})
const history = (games, seasonLabel = '2026-27') => ({ before: null, seasonLabel, dataThrough: '2026-12-15', games })

test('windows of 5, 10 and 20 against a season average that includes them', () => {
  assert.deepEqual([...WINDOWS], [5, 10, 20])
  const games = [...Array(25)].map((_, i) => game(i, '2026-27', i < 10 ? 30 : 20)) // the newest 10 score 30, the 15 before 20
  const s = summarize(history(games), 10)
  const pts = s.lines.find((l) => l.stat === 'pts')
  assert.equal(pts.recent, 30)
  assert.equal(pts.season, 24) // (10 x 30 + 15 x 20) / 25
  assert.equal(pts.diff, 6)
  assert.deepEqual([s.games, s.seasonGames, s.outsideWindow, s.borrowed], [10, 25, 15, 0])
  assert.equal(summarize(history(games), 20).lines[0].recent, 25)
  assert.deepEqual(s.lines.map((l) => l.stat), HISTORY_ORDER)
  assert.equal(HISTORY_ORDER[0], 'pts')
})

test('a season crossover says how many games were borrowed, and they are not in the season average', () => {
  const games = [game(0, '2026-27', 10), game(1, '2026-27', 20), ...[2, 3, 4, 5].map((i) => game(i, '2025-26', 40))]
  const s = summarize(history(games), 5)
  assert.deepEqual([s.games, s.borrowed, s.seasonGames, s.outsideWindow], [5, 3, 2, 0])
  assert.equal(s.lines[0].recent, 30)
  assert.equal(s.lines[0].season, 15)
})

test('a played zero counts, a missing value does not, and no games this season means no season average', () => {
  const s = summarize(history([game(0, '2026-27', 0), game(1, '2026-27', 10), game(2, '2026-27', null)]), 5)
  assert.equal(s.lines[0].recent, 5)
  assert.equal(s.games, 3) // fewer than asked: the count says so
  const old = summarize(history([game(0, '2025-26', 12)]), 10) // nothing yet this season
  assert.deepEqual([old.lines[0].season, old.lines[0].diff, old.seasonGames, old.borrowed], [null, null, 0, 1])
  const rookie = summarize(history([]), 10)
  assert.deepEqual([rookie.games, rookie.firstDate, rookie.lines[0].recent], [0, null, null])
})

test('the history query: one player, regular season, played only, strictly before the date, and room for a whole season', () => {
  assert.match(HISTORY_SQL, /person_id = :id AND game_type = 'regular-season' AND played/)
  assert.match(HISTORY_SQL, /game_date < CAST\(nullif\(:before, ''\) AS DATE\)/)
  assert.match(HISTORY_SQL, /ORDER BY game_date DESC, game_id DESC/)
  assert.ok(HISTORY_LIMIT >= 82 + Math.max(...WINDOWS) - 2)
  const tables = [...(HISTORY_SQL + DATA_THROUGH_SQL + ALL_PLAYERS_SQL).matchAll(/workspace\.nba_v2_\w+\.\w+/g)].map((m) => m[0])
  assert.deepEqual([...new Set(tables)].sort(), ['workspace.nba_v2_gold.player_form', 'workspace.nba_v2_gold.player_season_games']) // nothing new to grant
})

test('rows become the history; "this season" follows the cutoff date, else the data', () => {
  const row = ['g1', '2026-12-14', 'BOS', 'WAS', 'true', '2026-27', '21.5', '0', '0', '2', '3']
  const h = mapHistory([row], [['2026-12-15']])
  assert.deepEqual(h.games[0], { id: 'g1', date: '2026-12-14', team: 'BOS', opp: 'WAS', isHome: true, seasonLabel: '2026-27', stats: { minutes: 21.5, pts: 0, fg3m: 0, reb: 2, ast: 3 } })
  assert.deepEqual([h.before, h.seasonLabel, h.dataThrough], [null, '2026-27', '2026-12-15'])
  assert.equal(mapHistory([], [['2026-12-15']], '2026-03-01').seasonLabel, '2025-26')
  assert.equal(seasonLabelOf('2026-10-20'), '2026-27')
  assert.equal(seasonLabelOf('2027-04-12'), '2026-27')
  assert.equal(seasonLabelOf(null), null)
  assert.deepEqual(mapAllPlayers([['1', 'A B', 'NYK']]), [{ id: '1', name: 'A B', team: 'NYK' }])
})
