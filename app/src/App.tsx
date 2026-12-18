import { useEffect, useState, type CSSProperties } from 'react'
import { fetchAllPlayers, fetchHistory, fetchNextGame, fetchPlayers, fetchTeams } from './api.ts'
import { PlayerAvatar, TeamBadge } from './components/Avatar.tsx'
import { CourtBackground } from './components/CourtBackground.tsx'
import { PageSwitch } from './components/PageSwitch.tsx'
import { PlayerDetails } from './components/PlayerDetails.tsx'
import { PlayerSearch } from './components/PlayerSearch.tsx'
import { RecentForm } from './components/RecentForm.tsx'
import { SelectedGame } from './components/SelectedGame.tsx'
import { TeamTabs } from './components/TeamTabs.tsx'
import { shortDate, teamLabel } from './lib/format.ts'
import { chartPalette } from './lib/hex.ts'
import { DEFAULT_WINDOW, type History } from './lib/history.ts'
import { oppFromHash, parseHash, playerFromHash, rememberTeam } from './lib/pages.ts'
import { comparisonText, gameTitle, keepPlayer, matchupFor, missingText, opponentIn } from './lib/selection.ts'
import { pillClass, pillStyle } from './lib/styles.ts'
import { readableOn } from './lib/teams.ts'
import { teamLook } from './lib/teamTheme.ts'
import { THEME } from './lib/themes.ts'
import { useMovedPlayer } from './lib/useMovedPlayer.ts'
import { useSelectedGame } from './lib/useSelectedGame.ts'
import type { NextGame, PlayerOption, Team } from './types.ts'

const selectClass =
  'h-12 rounded-xl border border-(--pillBorder) bg-(--inputBg) px-3.5 text-[15px] font-semibold text-(--text) disabled:opacity-50'
const labelClass = 'text-xs font-semibold tracking-wider text-(--muted) uppercase'
const warn = 'rounded-xl border border-(--warnBorder) bg-(--warnBg) px-4 py-3 text-sm text-(--warnText)'

function errorText(e: unknown): string {
  return e instanceof Error ? e.message : 'Something went wrong.'
}

/**
 * The Players page: one player, one game, and how that player has been doing going into it. The team, player and game come from the
 * address (or are picked here). Everything the page showed before sits behind "Show details".
 */
export default function App() {
  const [teams, setTeams] = useState<Team[] | null>(null)
  const [team, setTeam] = useState(() => parseHash(window.location.hash).team)
  const [players, setPlayers] = useState<PlayerOption[] | null>(null)
  const [playerId, setPlayerId] = useState(() => playerFromHash(window.location.hash))
  const [everyone, setEveryone] = useState<{ id: string; name: string; team: string }[] | null>(null)
  const [opp, setOpp] = useState(() => oppFromHash(window.location.hash)) // an opponent chosen by hand (meetings panel), or carried in the address
  const [next, setNext] = useState<{ team: string; game: NextGame | null; failed: boolean } | null>(null)
  const [loaded, setLoaded] = useState<{ key: string; history: History | null; error: string }>({ key: '', history: null, error: '' })
  const [size, setSize] = useState<number>(DEFAULT_WINDOW)
  const [browse, setBrowse] = useState(false)
  const [details, setDetails] = useState(false)
  const [error, setError] = useState('')
  const [attempt, setAttempt] = useState(0) // bumped by "Try again"

  const selected = useSelectedGame()
  const moved = useMovedPlayer(team, teams, players, playerId, (t) => {
    setTeam(t)
    setPlayers(null)
  })

  function chooseTeam(code: string) {
    selected.clear() // the selected game, player and opponent belonged to the old team
    moved.clearNotice()
    setOpp('')
    setTeam(code)
    setPlayers(null)
    setPlayerId('')
  }
  function choosePlayer(id: string) {
    moved.clearNotice()
    setPlayerId(id)
  }
  function pickFound(p: { id: string; team: string }) {
    moved.clearNotice()
    if (p.team !== team) {
      if (!opponentIn(selected.game, p.team)) selected.clear() // the game belonged to the other team
      setOpp('')
      setTeam(p.team)
      setPlayers(null)
    }
    setPlayerId(p.id)
  }

  useEffect(() => {
    let cancelled = false
    fetchTeams('regular-season')
      .then((list) => {
        if (cancelled) return
        setTeams(list)
        setTeam((current) => (list.some((t) => t.team === current) ? current : list.some((t) => t.team === 'NYK') ? 'NYK' : (list[0]?.team ?? '')))
      })
      .catch((e) => !cancelled && setError(errorText(e)))
    // Search is an extra: without it the team and player lists still work.
    fetchAllPlayers()
      .then((list) => !cancelled && setEveryone(list))
      .catch(() => !cancelled && setEveryone([]))
    return () => {
      cancelled = true
    }
  }, [attempt])

  // The chosen team's players. A chosen player stays chosen even if the list does not have them (see useMovedPlayer).
  useEffect(() => {
    if (!team || !teams) return
    let cancelled = false
    fetchPlayers(team, 'regular-season')
      .then((list) => {
        if (cancelled) return
        setPlayers(list)
        setPlayerId((current) => keepPlayer(current, list).playerId)
      })
      .catch((e) => !cancelled && setError(errorText(e)))
    return () => {
      cancelled = true
    }
  }, [team, teams, attempt])

  // The team's next game. If it cannot be read, the player's form still shows.
  useEffect(() => {
    if (!team) return
    let cancelled = false
    fetchNextGame(team)
      .then((r) => !cancelled && setNext({ team, game: r.next, failed: false }))
      .catch(() => !cancelled && setNext({ team, game: null, failed: true }))
    return () => {
      cancelled = true
    }
  }, [team, attempt])

  // Which game the page is about, once the selected game (if any) and the next game are known.
  const waiting = (!!selected.gameId && !selected.game && !selected.unavailable) || next?.team !== team
  const nextGame = next?.team === team ? next.game : null
  const matchup = matchupFor(selected.game, team, nextGame)
  const listed = !!playerId && !!players?.some((pl) => pl.id === playerId)
  const key = listed && !waiting ? `${playerId}|${matchup.before}|${attempt}` : ''

  // The player's games before that date. An answer is shown only for the player and date it was asked for.
  useEffect(() => {
    if (!key) return
    let cancelled = false
    const [id, before] = key.split('|')
    fetchHistory(id, before)
      .then((history) => !cancelled && setLoaded({ key, history, error: '' }))
      .catch((e) => !cancelled && setLoaded({ key, history: null, error: errorText(e) }))
    return () => {
      cancelled = true
    }
  }, [key])

  const history = loaded.key === key && key ? loaded.history : null
  const historyError = loaded.key === key && key ? loaded.error : ''

  // The opponent shown: one chosen by hand, else the other team in the game.
  const gameOpp = matchup.game ? (matchup.game.home === team ? matchup.game.away : matchup.game.home) : ''
  const oppShown = (opp && opp !== team ? opp : '') || gameOpp
  // A selected game has its own note about a different opponent (see SelectedGame).
  const comparison = selected.game || waiting || opp === team ? '' : comparisonText(opp, gameOpp)
  // Only a selected game or a hand-picked opponent goes into the address, so a plain link always means "the next game".
  const oppCarried = opp && opp !== team ? opp : opponentIn(selected.game, team)
  useEffect(() => rememberTeam('players', team, 'overview', playerId, oppCarried, selected.gameId), [team, playerId, oppCarried, selected.gameId])

  const look = teamLook(team)
  // Selected buttons and tooltip bubbles take the team's bright colour.
  const bright = chartPalette(team).top
  const rootStyle = {
    ...THEME,
    ...look.vars,
    '--pillOn': bright,
    '--pillOnText': readableOn(bright),
    background: 'var(--bg)',
    color: 'var(--text)',
    fontFamily: 'Inter, system-ui, sans-serif',
  } as CSSProperties

  const name = players?.find((pl) => pl.id === playerId)?.name ?? ''
  const tryAgain = () => {
    setError('')
    setAttempt((n) => n + 1)
  }

  return (
    <div className="relative isolate min-h-screen px-6 pt-8 pb-14" style={rootStyle}>
      {/* The spotlight: fixed to the screen so it stays put while the page scrolls, behind everything else. */}
      {look.wash !== 'none' && <div aria-hidden className="pointer-events-none fixed inset-0 -z-10" style={{ backgroundImage: look.wash }} />}
      <CourtBackground key={team} />
      <div className="mx-auto flex max-w-[1200px] flex-col gap-4 md:gap-[22px]">
        <header className="flex flex-wrap items-center justify-between gap-4">
          <div className="flex flex-col gap-0.5">
            <div className="text-[22px] font-semibold tracking-tight" style={{ fontFamily: 'var(--display)' }}>
              Player form
            </div>
            <div className="text-[13px] text-(--muted)">How a player has been doing going into a game</div>
          </div>
          <PageSwitch page="players" team={team} opp={oppCarried} player={playerId} game={selected.gameId} />
        </header>

        <TeamTabs view="overview" page="players" team={team} player={playerId} opp={oppCarried} game={selected.gameId} />

        <div className="flex flex-col gap-3">
          <div className="flex flex-wrap items-end gap-2">
            <div className="min-w-44 flex-1 md:max-w-md">
              <PlayerSearch players={everyone} onPick={pickFound} />
            </div>
            <button type="button" aria-expanded={browse || moved.absent} className={`${pillClass} h-12`} style={pillStyle(false)} onClick={() => setBrowse(!browse)}>
              Browse by team
            </button>
          </div>
          {(browse || moved.absent) && (
            <div className="flex flex-wrap items-end gap-4">
              <label className="flex max-w-80 min-w-56 flex-1 flex-col gap-1.5">
                <span className={labelClass}>Team</span>
                <select className={selectClass} value={team} disabled={!teams} onChange={(e) => chooseTeam(e.target.value)}>
                  {!teams && <option value="">Loading teams...</option>}
                  {teams?.map((t) => (
                    <option key={t.team} value={t.team}>
                      {teamLabel(t.team)}
                    </option>
                  ))}
                </select>
              </label>
              <label className="flex max-w-80 min-w-56 flex-1 flex-col gap-1.5">
                <span className={labelClass}>Player</span>
                <select className={selectClass} value={playerId} disabled={!players} onChange={(e) => choosePlayer(e.target.value)}>
                  {!players && <option value="">Loading players...</option>}
                  {moved.absent && <option value={playerId}>Choose a player</option>}
                  {players?.map((pl) => (
                    <option key={pl.id} value={pl.id}>
                      {pl.name}
                    </option>
                  ))}
                </select>
              </label>
            </div>
          )}
        </div>

        <div aria-live="polite" className="flex flex-col gap-3">
          {moved.notice && <div className="rounded-xl border border-(--border) bg-(--panel) px-4 py-3 text-sm" role="status">{moved.notice}</div>}
          {moved.missing && <div className={warn} role="alert">{missingText(team)}</div>}
          {(error || historyError) && (
            <div className={`flex max-w-3xl flex-wrap items-center gap-3 ${warn}`} role="alert">
              <span>{error || historyError}</span>
              <button type="button" onClick={tryAgain} className="min-h-11 cursor-pointer rounded-full border border-(--warnBorder) px-4 font-semibold">
                Try again
              </button>
            </div>
          )}
        </div>

        {listed && (
          <section className="flex flex-col gap-3" aria-label="Player and game">
            <div className="flex items-center gap-3 md:gap-4">
              <PlayerAvatar name={name} playerId={playerId} size={64} />
              <div className="flex min-w-0 flex-col gap-1.5">
                <div className="flex flex-wrap items-center gap-3">
                  <h1 className="m-0 text-[26px] leading-[1.1] md:text-[36px] font-semibold tracking-tight" style={{ fontFamily: 'var(--display)' }}>
                    {name}
                  </h1>
                  <span className="inline-flex items-center gap-2 text-[15px] font-semibold text-(--accent)">
                    <TeamBadge abbrev={team} size={32} />
                    {team}
                  </span>
                </div>
                <div className="text-[14px] text-(--muted)">
                  {!matchup.isSelected && !waiting && (matchup.game ? <>Next game <strong className="text-(--text)">{gameTitle({ ...matchup.game, gameType: 'regular-season', isFinal: false })}</strong> · </> : next?.failed ? 'The matchup could not be read · ' : 'No game on the schedule · ')}
                  {history?.dataThrough ? `Data through ${shortDate(history.dataThrough)}` : 'Data date loading'}
                </div>
              </div>
            </div>
            {comparison && <div className="rounded-xl border border-(--border) bg-(--panel) px-4 py-3 text-sm" role="status">{comparison}</div>}
          </section>
        )}

        <SelectedGame
          game={selected.game}
          unavailable={selected.unavailable}
          team={team}
          opp={opp}
          extra={
            selected.game?.gameType === 'playoffs'
              ? 'The numbers below are regular-season games. Playoff numbers are under Details.'
              : selected.game?.isFinal
                ? 'This game is over. The numbers below are as of before it.'
                : undefined
          }
          onClear={() => {
            selected.clear()
            setOpp('')
          }}
        />

        {history ? (
          <RecentForm key={playerId} history={history} window={size} onWindow={setSize} />
        ) : (
          !error && !historyError && !moved.absent && <div className="text-sm text-(--muted)">Loading... the database may be waking up, which can take up to a minute.</div>
        )}

        {listed && (
          <>
            <div>
              <button type="button" aria-expanded={details} className={pillClass} style={pillStyle(details)} onClick={() => setDetails(!details)}>
                {details ? 'Hide details' : 'Show details'}
              </button>
              <span className="ml-3 text-[13px] text-(--muted)">Ranges, box scores, season chart, meetings with an opponent and combined stats</span>
            </div>
            {details && (
              <PlayerDetails
                key={playerId}
                playerId={playerId}
                name={name}
                team={team}
                opp={oppShown === team ? '' : oppShown}
                onOpp={setOpp}
                initialType={selected.game?.gameType === 'playoffs' ? 'playoffs' : 'regular-season'}
              />
            )}
          </>
        )}

        <p className="max-w-3xl text-xs leading-normal text-(--muted)">
          Recent games describe what has happened. They are not a forecast; see Predictions for that. Source: sportsdataverse (MIT, CC BY 4.0).
        </p>
      </div>
    </div>
  )
}
