import express from 'express'
import { existsSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import { sql } from './databricks.mjs'
import {
  FORM_SQL, GAMELOG_SQL, GAME_DETAIL_SQL, GAMES_SQL, MEETINGS_SQL, SEASON_SQL, UPCOMING_SQL, addUpcoming, mapForm, mapGameDetail, mapGameLog, mapGames, mapMeetings, mapPlayers, mapRoster, ROSTER_SQL, mapSeason, mapTeams, playersSqlFor, teamsSqlFor, validGameType,
  validGameId, validPlayerId, validTeam,
} from './queries.mjs'
import { LEAGUE_CONTEXT_SQL, NEXT_GAME_SQL, TEAM_CONTEXT_GAMES_SQL, TEAM_CONTEXT_SQL, mapBuckets, mapNextGame, mapTeamContextGames } from './contextQueries.mjs'
import { LEAGUE_PLAYER_CONTEXT_SQL, PLAYER_CONTEXT_GAMES_SQL, PLAYER_CONTEXT_SQL, PLAYER_TEAM_SQL, mapPlayerBuckets, mapPlayerContextGames, mapPlayerTeam } from './playerContextQueries.mjs'
import { ALL_PLAYERS_SQL, DATA_THROUGH_SQL, HISTORY_SQL, mapAllPlayers, mapHistory } from './historyQueries.mjs'
import { DEFENSE_PLAYERS_SQL, LEAGUE_DEFENSE_SQL, TEAM_DEFENSE_SQL, mapDefense, mapDefensePlayers } from './defenseQueries.mjs'
import { GAME_SQL, SLATE_AVERAGES_SQL, SLATE_SQL, mapGameInfo, mapSlate, validDate } from './slateQueries.mjs'
import {
  LEAGUE_SQL, RANKING_SQL, TEAM_FORM_SQL, TEAM_GAMES_SQL, TEAM_LOG_SQL, TEAM_MEETINGS_SQL, mapLeague, mapRanking, mapTeamForm, mapTeamGames, mapTeamLog, mapTeamMeetings,
} from './teamQueries.mjs'

const app = express()
const dist = fileURLToPath(new URL('../dist', import.meta.url))

// Keep answers for a few minutes so a sleeping or busy warehouse is not asked the same thing again.
// The gold tables only change once a day, so this is safe.
const cache = new Map()
async function cached(key, ttlMs, load) {
  const hit = cache.get(key)
  if (hit && Date.now() < hit.until) return hit.value
  const value = await load()
  cache.set(key, { value, until: Date.now() + ttlMs })
  return value
}
const FIVE_MINUTES = 5 * 60 * 1000

function fail(res, label, err) {
  console.error(`${label} failed:`, err.message)
  res.status(500).json({ ok: false, error: 'Could not read the data. Try again in a minute.' })
}

// One fixed query, no user input: proves the app can read the gold table.
app.get('/api/health', async (_req, res) => {
  try {
    const [row] = await sql(
      'SELECT count(*) AS rows, max(last_game_date) AS last_game_date FROM workspace.nba_v2_gold.player_form',
    )
    res.json({ ok: true, table: 'player_form', rows: Number(row[0]), lastGameDate: row[1] })
  } catch (err) {
    console.error('health check failed:', err.message)
    res.status(500).json({ ok: false, error: err.message })
  }
})

// Teams for the page's game type (?type=regular-season, the default, or ?type=playoffs): the 30 teams with a player this
// season, or the teams that were in the latest playoffs.
app.get('/api/teams', async (req, res) => {
  const type = req.query.type ?? 'regular-season'
  if (!validGameType(type)) return res.status(400).json({ ok: false, error: 'Type must be regular-season or playoffs.' })
  try {
    res.json(await cached(`teams:${type}`, FIVE_MINUTES, async () => mapTeams(await sql(teamsSqlFor(type)))))
  } catch (err) {
    fail(res, 'teams', err)
  }
})

// The matchup roster: this season's players on one team with their last-10 averages and starts in those games (regular season).
app.get('/api/teams/:team/roster', async (req, res) => {
  const { team } = req.params
  if (!validTeam(team)) return res.status(400).json({ ok: false, error: 'Team must be three capital letters.' })
  try {
    res.json(
      await cached(`roster:${team}`, FIVE_MINUTES, async () => ({
        players: mapRoster(await sql(ROSTER_SQL, [{ name: 'team', value: team, type: 'STRING' }])),
      })),
    )
  } catch (err) {
    fail(res, 'roster', err)
  }
})

// Players on one team for the page's game type: this season's roster, or the players who played the latest playoffs
// for that team. Most minutes first.
app.get('/api/teams/:team/players', async (req, res) => {
  const { team } = req.params
  const type = req.query.type ?? 'regular-season'
  if (!validTeam(team)) return res.status(400).json({ ok: false, error: 'Team must be three capital letters.' })
  if (!validGameType(type)) return res.status(400).json({ ok: false, error: 'Type must be regular-season or playoffs.' })
  try {
    res.json(
      await cached(`players:${team}:${type}`, FIVE_MINUTES, async () =>
        mapPlayers(await sql(playersSqlFor(type), [{ name: 'team', value: team, type: 'STRING' }])),
      ),
    )
  } catch (err) {
    fail(res, 'players', err)
  }
})

// One player's last-10 form for every stat, for one game type (?type=regular-season, the default, or ?type=playoffs).
// A player with no games of that type: 404 for the regular season (not a player we list), {"none":true} for the playoffs
// (many players have not played one, and the page says so in plain words).
app.get('/api/players/:id/form', async (req, res) => {
  const { id } = req.params
  const type = req.query.type ?? 'regular-season'
  if (!validPlayerId(id)) return res.status(400).json({ ok: false, error: 'Player id must be digits.' })
  if (!validGameType(type)) return res.status(400).json({ ok: false, error: 'Type must be regular-season or playoffs.' })
  try {
    const form = await cached(`form:${id}:${type}`, FIVE_MINUTES, async () =>
      mapForm(await sql(FORM_SQL, [{ name: 'id', value: id, type: 'BIGINT' }, { name: 'gt', value: type, type: 'STRING' }])),
    )
    if (form === null) {
      if (type === 'playoffs') return res.json({ none: true, gameType: type })
      return res.status(404).json({ ok: false, error: 'No such player.' })
    }
    res.json(form)
  } catch (err) {
    fail(res, 'form', err)
  }
})

// The team's next regular-season game, for the matchup shown when no game was selected.
app.get('/api/teams/:team/next-game', async (req, res) => {
  const { team } = req.params
  if (!validTeam(team)) return res.status(400).json({ ok: false, error: 'Team must be three capital letters.' })
  try {
    res.json(
      await cached(`next:${team}`, FIVE_MINUTES, async () => ({
        next: mapNextGame(await sql(NEXT_GAME_SQL, [{ name: 'team', value: team, type: 'STRING' }, { name: 'gt', value: 'regular-season', type: 'STRING' }])),
      })),
    )
  } catch (err) {
    fail(res, 'next game', err)
  }
})

// Every player of this season with their team, so a player can be looked up without knowing the team.
app.get('/api/players', async (_req, res) => {
  try {
    res.json(await cached('all-players', FIVE_MINUTES, async () => mapAllPlayers(await sql(ALL_PLAYERS_SQL))))
  } catch (err) {
    fail(res, 'all players', err)
  }
})

// One player's regular-season games played before a date (?before=2026-12-18; without it, all), newest first: the single history the
// last 5, 10, 20 and the season average are all made from.
app.get('/api/players/:id/history', async (req, res) => {
  const { id } = req.params
  const before = req.query.before ?? ''
  if (!validPlayerId(id)) return res.status(400).json({ ok: false, error: 'Player id must be digits.' })
  if (before !== '' && !validDate(before)) return res.status(400).json({ ok: false, error: 'Before must look like 2026-11-14.' })
  try {
    res.json(
      await cached(`history:${id}:${before}`, FIVE_MINUTES, async () => {
        const [rows, through] = await Promise.all([
          sql(HISTORY_SQL, [{ name: 'id', value: id, type: 'BIGINT' }, { name: 'before', value: before, type: 'STRING' }]),
          cached('data-through', FIVE_MINUTES, () => sql(DATA_THROUGH_SQL)),
        ])
        return mapHistory(rows, through, before)
      }),
    )
  } catch (err) {
    fail(res, 'history', err)
  }
})

// One player's last 10 games played of one game type (?type=regular-season, the default, or ?type=playoffs), oldest first.
app.get('/api/players/:id/games', async (req, res) => {
  const { id } = req.params
  const type = req.query.type ?? 'regular-season'
  if (!validPlayerId(id)) return res.status(400).json({ ok: false, error: 'Player id must be digits.' })
  if (!validGameType(type)) return res.status(400).json({ ok: false, error: 'Type must be regular-season or playoffs.' })
  try {
    res.json(
      await cached(`games:${id}:${type}`, FIVE_MINUTES, async () =>
        mapGames(await sql(GAMES_SQL, [{ name: 'id', value: id, type: 'BIGINT' }, { name: 'gt', value: type, type: 'STRING' }])),
      ),
    )
  } catch (err) {
    fail(res, 'games', err)
  }
})

// One player's last 15 games played of one game type (?type=regular-season, the default, or ?type=playoffs), newest first:
// the box-score table. Any opponent.
app.get('/api/players/:id/log', async (req, res) => {
  const { id } = req.params
  const type = req.query.type ?? 'regular-season'
  if (!validPlayerId(id)) return res.status(400).json({ ok: false, error: 'Player id must be digits.' })
  if (!validGameType(type)) return res.status(400).json({ ok: false, error: 'Type must be regular-season or playoffs.' })
  try {
    res.json(
      await cached(`log:${id}:${type}`, FIVE_MINUTES, async () =>
        mapGameLog(await sql(GAMELOG_SQL, [{ name: 'id', value: id, type: 'BIGINT' }, { name: 'gt', value: type, type: 'STRING' }])),
      ),
    )
  } catch (err) {
    fail(res, 'log', err)
  }
})

// One game of one player (the click on a hexagon): his full box score and the team's final score. A game he missed comes back with
// played = false. Bad ids are refused (400); a game with no row for him is a 404.
app.get('/api/players/:id/game/:gameId', async (req, res) => {
  const { id, gameId } = req.params
  if (!validPlayerId(id)) return res.status(400).json({ ok: false, error: 'Player id must be digits.' })
  if (!validGameId(gameId)) return res.status(400).json({ ok: false, error: 'Game id must be digits.' })
  try {
    const detail = await cached(`pgame:${id}:${gameId}`, FIVE_MINUTES, async () =>
      mapGameDetail(await sql(GAME_DETAIL_SQL, [{ name: 'id', value: id, type: 'BIGINT' }, { name: 'gid', value: gameId, type: 'STRING' }])),
    )
    if (!detail) return res.status(404).json({ ok: false, error: 'No such game for this player.' })
    res.json(detail)
  } catch (err) {
    fail(res, 'game detail', err)
  }
})

// One player's games against one opponent (?opp=NYK), of one game type: this season's meetings, else the last 7 earlier ones.
app.get('/api/players/:id/meetings', async (req, res) => {
  const { id } = req.params
  const type = req.query.type ?? 'regular-season'
  const opp = req.query.opp
  if (!validPlayerId(id)) return res.status(400).json({ ok: false, error: 'Player id must be digits.' })
  if (!validGameType(type)) return res.status(400).json({ ok: false, error: 'Type must be regular-season or playoffs.' })
  if (!validTeam(opp)) return res.status(400).json({ ok: false, error: 'Opponent must be a team abbreviation.' })
  try {
    res.json(
      await cached(`meetings:${id}:${type}:${opp}`, FIVE_MINUTES, async () =>
        mapMeetings(
          await sql(MEETINGS_SQL, [
            { name: 'id', value: id, type: 'BIGINT' },
            { name: 'gt', value: type, type: 'STRING' },
            { name: 'opp', value: opp, type: 'STRING' },
          ]),
        ),
      ),
    )
  } catch (err) {
    fail(res, 'meetings', err)
  }
})

// One player's season grid (every game of his team or teams, played or not) for the latest season. No grids = empty list.
// The games still to come (for the grid's outlines) for the grid's team; if that lookup fails the grid just has none.
async function withUpcoming(season) {
  const grid = season.grids.find((g) => g.gameType === 'regular-season')
  if (!grid) return season
  try {
    const rows = await sql(UPCOMING_SQL, [{ name: 'label', value: grid.seasonLabel, type: 'STRING' }, { name: 'teams', value: grid.team, type: 'STRING' }])
    return addUpcoming(season, rows)
  } catch {
    return addUpcoming(season, [])
  }
}

app.get('/api/players/:id/season', async (req, res) => {
  const { id } = req.params
  if (!validPlayerId(id)) return res.status(400).json({ ok: false, error: 'Player id must be digits.' })
  try {
    res.json(
      await cached(`season:${id}`, FIVE_MINUTES, async () =>
        await withUpcoming(mapSeason(await sql(SEASON_SQL, [{ name: 'id', value: id, type: 'BIGINT' }]))),
      ),
    )
  } catch (err) {
    fail(res, 'season', err)
  }
})

// The Advanced stats tab (Players): the player's team's next unplayed game, how the player's own games of this season split by
// situation (home/away, back-to-back, rest) including how many team games he played in each, and the league effect "vs each
// player's own average" over every season on record. Regular season and playoffs are never mixed.
app.get('/api/players/:id/context', async (req, res) => {
  const { id } = req.params
  const type = req.query.type ?? 'regular-season'
  if (!validPlayerId(id)) return res.status(400).json({ ok: false, error: 'Player id must be digits.' })
  if (!validGameType(type)) return res.status(400).json({ ok: false, error: 'Type must be regular-season or playoffs.' })
  try {
    const params = [{ name: 'id', value: id, type: 'BIGINT' }, { name: 'gt', value: type, type: 'STRING' }]
    const mine = await cached(`pctx:${id}:${type}`, FIVE_MINUTES, async () => {
      const [player, team] = await Promise.all([sql(PLAYER_CONTEXT_SQL, params).then(mapPlayerBuckets), sql(PLAYER_TEAM_SQL, params).then(mapPlayerTeam)])
      const next = team ? mapNextGame(await sql(NEXT_GAME_SQL, [{ name: 'team', value: team, type: 'STRING' }, { name: 'gt', value: type, type: 'STRING' }])) : null
      return { team, next, player }
    })
    const league = await cached(`plctx:${type}`, FIVE_MINUTES, async () =>
      mapPlayerBuckets(await sql(LEAGUE_PLAYER_CONTEXT_SQL, [{ name: 'gt', value: type, type: 'STRING' }])),
    )
    res.json({ ...mine, league })
  } catch (err) {
    fail(res, 'player context', err)
  }
})

// The games behind the Players Advanced tab's table: every team game of his newest season with whether he played and the
// situations it falls in, so a click can list the games on each side of a comparison.
app.get('/api/players/:id/context/games', async (req, res) => {
  const { id } = req.params
  const type = req.query.type ?? 'regular-season'
  if (!validPlayerId(id)) return res.status(400).json({ ok: false, error: 'Player id must be digits.' })
  if (!validGameType(type)) return res.status(400).json({ ok: false, error: 'Type must be regular-season or playoffs.' })
  try {
    res.json(
      await cached(`pctxg:${id}:${type}`, FIVE_MINUTES, async () =>
        mapPlayerContextGames(await sql(PLAYER_CONTEXT_GAMES_SQL, [{ name: 'id', value: id, type: 'BIGINT' }, { name: 'gt', value: type, type: 'STRING' }])),
      ),
    )
  } catch (err) {
    fail(res, 'player context games', err)
  }
})

// ---- Teams page (reads gold team_form and team_game_log). A team is named by its three-letter code. ----
// Same checks as the player routes: a bad team or type is refused (400) before it reaches SQL.
function teamRoute(path, label, work) {
  app.get(path, async (req, res) => {
    const { team } = req.params
    const type = req.query.type ?? 'regular-season'
    if (!validTeam(team)) return res.status(400).json({ ok: false, error: 'Team must be three capital letters.' })
    if (!validGameType(type)) return res.status(400).json({ ok: false, error: 'Type must be regular-season or playoffs.' })
    try {
      await work(req, res, team, type)
    } catch (err) {
      fail(res, label, err)
    }
  })
}
const teamParams = (team, type) => [{ name: 'team', value: team, type: 'STRING' }, { name: 'gt', value: type, type: 'STRING' }]

// One team's last-10 form for every stat, for one game type. A team with no games of that type: 404 for the regular season,
// {"none":true} for the playoffs (many teams have not played one).
teamRoute('/api/teams/:team/form', 'team form', async (_req, res, team, type) => {
  const form = await cached(`tform:${team}:${type}`, FIVE_MINUTES, async () => mapTeamForm(await sql(TEAM_FORM_SQL, teamParams(team, type))))
  if (form === null) {
    if (type === 'playoffs') return res.json({ none: true, gameType: type })
    return res.status(404).json({ ok: false, error: 'No such team.' })
  }
  res.json(form)
})

// One team's last 10 games played of one game type, oldest first (the sparklines).
teamRoute('/api/teams/:team/games', 'team games', async (_req, res, team, type) => {
  res.json(await cached(`tgames:${team}:${type}`, FIVE_MINUTES, async () => mapTeamGames(await sql(TEAM_GAMES_SQL, teamParams(team, type)))))
})

// One team's last 15 games played of one game type, newest first (the box-score table).
teamRoute('/api/teams/:team/log', 'team log', async (_req, res, team, type) => {
  res.json(await cached(`tlog:${team}:${type}`, FIVE_MINUTES, async () => mapTeamLog(await sql(TEAM_LOG_SQL, teamParams(team, type)))))
})

// One team's games against one opponent (?opp=NYK): this season's meetings, else filled from last season only.
teamRoute('/api/teams/:team/meetings', 'team meetings', async (req, res, team, type) => {
  const opp = req.query.opp
  if (!validTeam(opp)) return res.status(400).json({ ok: false, error: 'Opponent must be a team abbreviation.' })
  res.json(
    await cached(`tmeetings:${team}:${type}:${opp}`, FIVE_MINUTES, async () =>
      mapTeamMeetings(await sql(TEAM_MEETINGS_SQL, [...teamParams(team, type), { name: 'opp', value: opp, type: 'STRING' }])),
    ),
  )
})

// The Advanced stats tab: the team's next unplayed game with its rest situation, how the team's played games of this season
// split by situation (home/away, back-to-back, rest), and the same split for the whole league over every season on record.
teamRoute('/api/teams/:team/context', 'team context', async (_req, res, team, type) => {
  const params = teamParams(team, type)
  const [next, teamSplit] = await cached(`tctx:${team}:${type}`, FIVE_MINUTES, async () =>
    Promise.all([sql(NEXT_GAME_SQL, params).then(mapNextGame), sql(TEAM_CONTEXT_SQL, params).then(mapBuckets)]),
  )
  const league = await cached(`lctx:${type}`, FIVE_MINUTES, async () => mapBuckets(await sql(LEAGUE_CONTEXT_SQL, [{ name: 'gt', value: type, type: 'STRING' }])))
  res.json({ next, team: teamSplit, league })
})

// The games behind the Teams Advanced tab's table: the team's played games of its newest season, with the situations each falls in.
teamRoute('/api/teams/:team/context/games', 'team context games', async (_req, res, team, type) => {
  res.json(await cached(`tctxg:${team}:${type}`, FIVE_MINUTES, async () => mapTeamContextGames(await sql(TEAM_CONTEXT_GAMES_SQL, teamParams(team, type)))))
})

// Defense by position: what the opposing players put up against this team, grouped starter/bench x listed position, for the
// team's newest season of this game type, and the same grid for the whole league over every season on record.
teamRoute('/api/teams/:team/defense', 'team defense', async (_req, res, team, type) => {
  const mine = await cached(`tdef:${team}:${type}`, FIVE_MINUTES, async () => mapDefense(await sql(TEAM_DEFENSE_SQL, teamParams(team, type))))
  const league = await cached(`ldef:${type}`, FIVE_MINUTES, async () => mapDefense(await sql(LEAGUE_DEFENSE_SQL, [{ name: 'gt', value: type, type: 'STRING' }])))
  res.json({ team: mine, league })
})

// The opposing player-games behind the grid above: who put up what against this team, one row per player per game.
teamRoute('/api/teams/:team/defense/players', 'defense players', async (_req, res, team, type) => {
  res.json(await cached(`tdefp:${team}:${type}`, FIVE_MINUTES, async () => mapDefensePlayers(await sql(DEFENSE_PLAYERS_SQL, teamParams(team, type)))))
})

// Every team's season so far, per game, for one game type: what the Teams page ranks one team against.
app.get('/api/league/team-ranking', async (req, res) => {
  const type = req.query.type ?? 'regular-season'
  if (!validGameType(type)) return res.status(400).json({ ok: false, error: 'Type must be regular-season or playoffs.' })
  try {
    res.json(await cached(`rank:${type}`, FIVE_MINUTES, async () => mapRanking(await sql(RANKING_SQL, [{ name: 'gt', value: type, type: 'STRING' }]))))
  } catch (err) {
    fail(res, 'team ranking', err)
  }
})

// The league average of every team stat (per team game) for one game type, for the dotted line on the sparklines.
app.get('/api/league/team-averages', async (req, res) => {
  const type = req.query.type ?? 'regular-season'
  if (!validGameType(type)) return res.status(400).json({ ok: false, error: 'Type must be regular-season or playoffs.' })
  try {
    res.json(await cached(`league:${type}`, FIVE_MINUTES, async () => mapLeague(await sql(LEAGUE_SQL, [{ name: 'gt', value: type, type: 'STRING' }]))))
  } catch (err) {
    fail(res, 'league averages', err)
  }
})

// The games on one date (?date=2026-11-14) of one game type, for the Today's games page. A bad date or type is refused (400).
app.get('/api/games', async (req, res) => {
  const { date } = req.query
  const type = req.query.type ?? 'regular-season'
  if (!validDate(date)) return res.status(400).json({ ok: false, error: 'Date must look like 2026-11-14.' })
  if (!validGameType(type)) return res.status(400).json({ ok: false, error: 'Type must be regular-season or playoffs.' })
  try {
    res.json(
      await cached(`slate:${date}:${type}`, FIVE_MINUTES, async () =>
        mapSlate(
          await sql(SLATE_SQL, [{ name: 'date', value: date, type: 'STRING' }, { name: 'gt', value: type, type: 'STRING' }]),
          await sql(SLATE_AVERAGES_SQL, [{ name: 'gt', value: type, type: 'STRING' }]),
        ),
      ),
    )
  } catch (err) {
    fail(res, 'games on a date', err)
  }
})

// One game of this season's schedule by id, for the selected game a page link carries. 404 when the schedule does not have it.
app.get('/api/game/:gameId', async (req, res) => {
  const { gameId } = req.params
  if (!validGameId(gameId)) return res.status(400).json({ ok: false, error: 'Game id must be digits.' })
  try {
    const game = await cached(`game:${gameId}`, FIVE_MINUTES, async () => mapGameInfo(await sql(GAME_SQL, [{ name: 'gid', value: gameId, type: 'STRING' }])))
    if (!game) return res.status(404).json({ ok: false, error: 'That game is not on this season\'s schedule.' })
    res.json(game)
  } catch (err) {
    fail(res, 'one game', err)
  }
})

// The built React page.
if (existsSync(dist)) {
  app.use(express.static(dist))
  app.get('/{*splat}', (_req, res) => res.sendFile(`${dist}/index.html`))
}

const port = Number(process.env.DATABRICKS_APP_PORT || process.env.PORT || 8000)
app.listen(port, () => console.log(`listening on ${port}`))
