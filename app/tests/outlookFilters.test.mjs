import assert from 'node:assert/strict'
import test from 'node:test'
import { baselineFor, summarize } from '../src/lib/outlook.ts'
import { DEFAULT_FILTER, MIN_SHOWN, confidence, filterViews, formLine, headlineSentence, rowLabels, selectionLabel, thinNote, trend } from '../src/lib/outlookFilters.ts'

const stats = (o = {}) => ({ pts: 20, reb: 5, ast: 4, fg3m: 2, blk: 0, stl: 1, ...o })
const g = (id, date, isHome, pts = 20) => ({ id, date, opp: 'BOS', isHome, seasonLabel: '2026-27', values: { ...stats({ pts }), minutes: 30 } })

// 12 season games, newest first, alternating home (even) and away (odd); id = day number
const season = Array.from({ length: 12 }, (_, i) => g(`g${12 - i}`, `2026-11-${String(12 - i).padStart(2, '0')}`, (12 - i) % 2 === 0, 10 + (12 - i)))
const views = { last10: season.slice(0, 10), season, opponent: [g('m1', '2025-01-05', true, 33), g('m2', '2025-03-01', false, 12)] }
const ids = (v) => v.last10.map((x) => x.id)

test('the default filter (last 10, all games) shows exactly what the page showed before the filters', () => {
  const shown = filterViews(views, DEFAULT_FILTER)
  assert.deepEqual(ids(shown), ids(views))
  assert.deepEqual(shown.season, views.season)
  assert.deepEqual(shown.opponent, views.opponent)
})

test('Total is every game of this season; last 3 and last 5 are his latest games', () => {
  assert.equal(filterViews(views, { span: 'total', where: 'all' }).last10.length, 12)
  assert.deepEqual(ids(filterViews(views, { span: 3, where: 'all' })), ['g12', 'g11', 'g10'])
  assert.deepEqual(ids(filterViews(views, { span: 5, where: 'all' })), ['g12', 'g11', 'g10', 'g9', 'g8'])
})

test('home or away is applied BEFORE the count: last 5 away is five away games, reaching past his last 5 games', () => {
  const away = filterViews(views, { span: 5, where: 'away' })
  assert.deepEqual(ids(away), ['g11', 'g9', 'g7', 'g5', 'g3'])
  assert.ok(away.last10.every((x) => !x.isHome))
  const home = filterViews(views, { span: 3, where: 'home' })
  assert.deepEqual(ids(home), ['g12', 'g10', 'g8'])
})

test('last 5 away can reach back past his last 10 games, into the rest of the season', () => {
  const longAway = filterViews({ ...views, last10: season.slice(0, 10) }, { span: 10, where: 'away' })
  assert.deepEqual(ids(longAway), ['g11', 'g9', 'g7', 'g5', 'g3', 'g1'], 'only 6 away games exist, and g1 and g2 are outside his last 10; all six are shown')
})

test('the season and vs-opponent rows follow the home/away choice; the count only changes row one', () => {
  const shown = filterViews(views, { span: 3, where: 'away' })
  assert.equal(shown.season.length, 6)
  assert.ok(shown.season.every((x) => !x.isHome))
  assert.deepEqual(shown.opponent.map((x) => x.id), ['m2'])
})

test('the same game is never counted twice when his last 10 and the season overlap', () => {
  const shown = filterViews(views, { span: 10, where: 'all' })
  assert.equal(new Set(ids(shown)).size, shown.last10.length)
})

test('early in a season the selection can reach into last season through his last 10', () => {
  const prev = (i) => ({ ...g(`p${i}`, `2026-04-${String(20 - i).padStart(2, '0')}`, true), seasonLabel: '2025-26' })
  const early = { last10: [g('a2', '2026-11-02', true), g('a1', '2026-11-01', false), ...[1, 2, 3, 4, 5, 6, 7, 8].map(prev)], season: [g('a2', '2026-11-02', true), g('a1', '2026-11-01', false)], opponent: [] }
  assert.equal(filterViews(early, { span: 5, where: 'all' }).last10.length, 5)
  assert.equal(filterViews(early, { span: 'total', where: 'all' }).last10.length, 2)
})

test('filters never change the baseline: it is built from the unfiltered views', () => {
  const before = baselineFor(views, 'pts')
  filterViews(views, { span: 3, where: 'away' })
  assert.equal(baselineFor(views, 'pts'), before)
  assert.equal(views.last10.length, 10) // and the input is not changed
})

test('labels name the selection and the rows', () => {
  assert.equal(selectionLabel({ span: 5, where: 'away' }), 'Last 5 away')
  assert.equal(selectionLabel({ span: 'total', where: 'all' }), 'Total')
  assert.deepEqual(rowLabels({ span: 10, where: 'home' }, 'NOP', true), { last10: 'Last 10 home', season: 'Season home', opponent: 'vs NOP home' })
  assert.equal(rowLabels(DEFAULT_FILTER, null).opponent, 'Last 10 vs opponent')
})

test('thin samples are said out loud', () => {
  assert.equal(thinNote(0), 'no games')
  assert.equal(thinNote(1), 'only 1 game')
  assert.equal(thinNote(MIN_SHOWN - 1), 'only 2 games')
  assert.equal(thinNote(MIN_SHOWN), null)
})

test('confidence is the typical miss as a share of the baseline', () => {
  assert.equal(confidence(24.9, 5.9, 10), 'steady') // 24%
  assert.equal(confidence(36.4, 4.1, 10), 'steady')
  assert.equal(confidence(10, 3, 10), 'moderate') // 30%
  assert.equal(confidence(10, 5, 10), 'moderate') // exactly 50% is still moderate
  assert.equal(confidence(3.1, 2.1, 10), 'swingy') // 68%
  assert.equal(confidence(0, 0.6, 10), 'swingy') // a zero baseline cannot be steady
  assert.equal(confidence(24.9, 5.9, 4), 'limited history')
  assert.equal(confidence(null, 5.9, 10), null)
})

test('the headline sentence rounds, handles singular, and needs points', () => {
  assert.equal(headlineSentence('Jalen Brunson', { pts: 24.9, reb: 3.1, ast: 6.0, minutes: 36.4 }), 'Jalen Brunson: about 25 points, 3 rebounds, 6 assists in about 36 minutes.')
  assert.equal(headlineSentence('A B', { pts: 1.2, reb: 1.4, ast: 0.9, minutes: null }), 'A B: about 1 point, 1 rebound, 1 assist.')
  assert.equal(headlineSentence('A B', { pts: null, reb: 3, ast: 3, minutes: 30 }), null)
})

test('the form line appears only for a real gap, and says hot or cold', () => {
  const s = (n, avg) => ({ n, min: 0, avg, max: 40 })
  assert.equal(formLine(s(10, 28), s(23, 25)), 'Running hot: 28 points over his last 10 vs 25 for the season.')
  assert.equal(formLine(s(10, 20), s(23, 25)), 'Running cold: 20 points over his last 10 vs 25 for the season.')
  assert.equal(formLine(s(10, 26), s(23, 25)), null, 'under 10% apart')
  assert.equal(formLine(s(10, 28), s(8, 25)), null, 'too few season games')
  assert.equal(formLine(s(3, 40), s(23, 25)), null, 'too few recent games')
  assert.equal(formLine(null, s(23, 25)), null)
})

test('a tile trend needs 10% and half a unit, so tiny stats do not flicker', () => {
  const s = (n, avg) => ({ n, min: 0, avg, max: 9 })
  assert.deepEqual(trend(s(5, 28), s(20, 24)), { direction: 'hot', delta: 4 })
  assert.equal(trend(s(5, 20), s(20, 24)).direction, 'cold')
  assert.equal(trend(s(5, 0.3), s(20, 0.2)), null, 'a tenth of a block is noise')
  assert.equal(trend(s(2, 40), s(20, 24)), null, 'under 3 games')
  assert.equal(trend(s(5, 24.5), s(20, 24)), null)
})

test('summaries over a filtered selection work like any other games', () => {
  const away = filterViews(views, { span: 3, where: 'away' })
  assert.deepEqual(summarize(away.last10, 'pts'), { n: 3, min: 17, avg: 19, max: 21 }) // g11, g9, g7 scored 21, 19, 17
})
