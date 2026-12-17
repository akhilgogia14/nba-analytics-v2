import assert from 'node:assert/strict'
import test from 'node:test'
import { GAME_SQL, mapGameInfo } from '../server/slateQueries.mjs'
import { carried, gameFromHash, hashFor, rememberedHash } from '../src/lib/pages.ts'
import { gameNotes, gameTitle, keepPlayer, opponentIn } from '../src/lib/selection.ts'

const game = { id: '0022600400', date: '2026-12-18', home: 'BOS', away: 'NYK', gameType: 'regular-season', isFinal: false }
const link = '#/players?team=NYK&player=1628973&game=0022600400&opp=BOS'

test('the game rides in the address: digits of a game id only', () => {
  assert.equal(gameFromHash(link), '0022600400')
  assert.equal(gameFromHash('#/players?game=12'), '')
  assert.equal(gameFromHash('#/players?game=0022600400;x'), '')
  assert.equal(hashFor('players', 'NYK', 'overview', '1628973', 'BOS', '', '0022600400'), '#/players?team=NYK&player=1628973&game=0022600400&opp=BOS')
  assert.equal(hashFor('docs', 'NYK', 'overview', '1628973', '', '', '0022600400'), '#/docs?team=NYK')
})

test('a selection survives Players to Predictions to Teams and back', () => {
  let at = link
  for (const page of ['predictions', 'teams', 'today', 'players']) {
    const kept = carried(at, 'NYK')
    at = hashFor(page, 'NYK', 'overview', kept.player, 'BOS', '', kept.game)
  }
  assert.equal(carried(at, 'NYK').player, '1628973')
  assert.equal(carried(at, 'NYK').game, '0022600400')
})

test('choosing another team lets the old player and game go; a page with no team yet keeps them', () => {
  assert.deepEqual(carried(link, 'LAL'), { player: '', game: '' })
  assert.deepEqual(carried('#/players?player=1628973&game=0022600400', 'LAL'), { player: '1628973', game: '0022600400' })
  assert.equal(rememberedHash(link, 'teams', 'LAL'), '#/teams?team=LAL&opp=BOS')
  assert.equal(rememberedHash(link, 'teams', 'NYK'), '#/teams?team=NYK&player=1628973&game=0022600400&opp=BOS') // a page that passes neither keeps both
  assert.equal(rememberedHash(link, 'players', 'NYK', 'overview', '201939', '', ''), '#/players?team=NYK&player=201939') // what a page passes wins, empty included
})

test('a chosen player is never swapped for the first name on the list', () => {
  const list = [{ id: '1' }, { id: '2' }]
  assert.deepEqual(keepPlayer('', list), { playerId: '1', missing: false }) // nothing chosen: the list's first
  assert.deepEqual(keepPlayer('2', list), { playerId: '2', missing: false })
  assert.deepEqual(keepPlayer('9', list), { playerId: '9', missing: true }) // kept, and reported
  assert.deepEqual(keepPlayer('', []), { playerId: '', missing: false })
})

test('the opponent comes from the selected game, and mismatches are said plainly', () => {
  assert.equal(opponentIn(game, 'NYK'), 'BOS')
  assert.equal(opponentIn(game, 'BOS'), 'NYK')
  assert.equal(opponentIn(game, 'LAL'), '')
  assert.equal(opponentIn(null, 'NYK'), '')
  assert.deepEqual(gameNotes(game, 'NYK', 'BOS'), [])
  assert.deepEqual(gameNotes(game, 'NYK', ''), [])
  assert.match(gameNotes(game, 'NYK', 'POR')[0], /comparing against .*Trail Blazers.*against .*Celtics/)
  assert.match(gameNotes(game, 'LAL', 'POR')[0], /does not play in this game/)
  assert.match(gameTitle(game), /^NYK at BOS · /)
})

test('one game is read by id from the schedule table the app can already read', () => {
  assert.match(GAME_SQL, /FROM workspace\.nba_v2_gold\.game_slate\s+WHERE game_id = :gid/)
  assert.deepEqual(mapGameInfo([['0022600400', '2026-12-18', 'BOS', 'NYK', 'regular-season', 'false']]), game)
  assert.equal(mapGameInfo([]), null)
})
