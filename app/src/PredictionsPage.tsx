import { useEffect, useMemo, useState, type CSSProperties } from 'react'
import { fetchMeetings, fetchPlayerContext, fetchPlayers, fetchRecent, fetchSeason, fetchTeams } from './api.ts'
import { AddPick } from './components/AddPick.tsx'
import { CourtBackground } from './components/CourtBackground.tsx'
import { OutlookFilters } from './components/OutlookFilters.tsx'
import { OutlookCharts } from './components/OutlookCharts.tsx'
import { OutlookHeadline } from './components/OutlookHeadline.tsx'
import { OutlookTable } from './components/OutlookTable.tsx'
import { PageSwitch } from './components/PageSwitch.tsx'
import { SelectedGame } from './components/SelectedGame.tsx'
import { keepPlayer, missingText } from './lib/selection.ts'
import { useMovedPlayer } from './lib/useMovedPlayer.ts'
import { useSelectedGame } from './lib/useSelectedGame.ts'
import { nextGameFacts } from './lib/context.ts'
import { shortDate, teamLabel } from './lib/format.ts'
import { chartPalette } from './lib/hex.ts'
import { DEFAULT_FILTER, filterViews } from './lib/outlookFilters.ts'
import { fromMeeting, fromRecent, seasonGames, type Views } from './lib/outlook.ts'
import { oppFromHash, parseHash, playerFromHash, rememberTeam } from './lib/pages.ts'
import { PICK_STATS } from './lib/picks.ts'
import { panelStyle } from './lib/styles.ts'
import { readableOn } from './lib/teams.ts'
import { teamLook } from './lib/teamTheme.ts'
import { THEME } from './lib/themes.ts'
import type { NextGame, PlayerOption, Team } from './types.ts'

const selectClass =
  'h-12 rounded-xl border border-(--pillBorder) bg-(--inputBg) px-3.5 text-[15px] font-semibold text-(--text) disabled:opacity-50'
const labelClass = 'text-xs font-semibold tracking-wider text-(--muted) uppercase'
const GAME_TYPE = 'regular-season' as const

function errorText(e: unknown): string {
  return e instanceof Error ? e.message : 'Something went wrong.'
}

/**
 * Predictions (first version, no model yet): for the chosen player's NEXT game, what his past games say about each stat: the lowest,
 * average and highest over three views (his last 10 games, this season, and his last 10 against that opponent). Regular season only
 * for now. The numbers describe what has happened; they are not a forecast from a fitted model.
 */
export default function PredictionsPage() {
  const [teams, setTeams] = useState<Team[] | null>(null)
  const [team, setTeam] = useState(() => parseHash(window.location.hash).team)
  const [players, setPlayers] = useState<PlayerOption[] | null>(null)
  const [playerId, setPlayerId] = useState(() => playerFromHash(window.location.hash))
  const [next, setNext] = useState<NextGame | null | undefined>(undefined) // undefined = still loading, null = no game scheduled
  const [views, setViews] = useState<Views | null>(null)
  const [addrOpp] = useState(() => oppFromHash(window.location.hash)) // an opponent chosen on another page (the address), used for the vs-opponent row
  const [oppUsed, setOppUsed] = useState<string | null>(null) // the opponent the third row is about: the address one, else his next opponent
  const [filter, setFilter] = useState(DEFAULT_FILTER) // which games to show (the baseline never changes with it); kept when the player changes
  const [error, setError] = useState('')
  const [attempt, setAttempt] = useState(0)

  const selected = useSelectedGame()
  const moved = useMovedPlayer(team, teams, players, playerId, (t) => {
    setTeam(t)
    setPlayers(null)
  })
  function chooseTeam(code: string) {
    selected.clear() // the selected game and player belonged to the old team
    moved.clearNotice()
    setTeam(code)
    setPlayers(null)
    setPlayerId('')
    setNext(undefined)
    setViews(null)
    setError('')
  }
  function choosePlayer(id: string) {
    moved.clearNotice()
    setPlayerId(id)
    setNext(undefined)
    setViews(null)
    setError('')
  }

  useEffect(() => {
    let cancelled = false
    fetchTeams(GAME_TYPE)
      .then((list) => {
        if (cancelled) return
        setTeams(list)
        setTeam((current) => (list.some((t) => t.team === current) ? current : list.some((t) => t.team === 'NYK') ? 'NYK' : (list[0]?.team ?? '')))
      })
      .catch((e) => !cancelled && setError(errorText(e)))
    return () => {
      cancelled = true
    }
  }, [attempt])

  useEffect(() => {
    if (!team || !teams) return
    let cancelled = false
    fetchPlayers(team, GAME_TYPE)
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

  useEffect(() => rememberTeam('predictions', team, 'overview', playerId, undefined, selected.gameId), [team, playerId, selected.gameId])

  // The player's next game (which names the opponent), then his three sets of past games.
  const listed = !!playerId && !!players?.some((pl) => pl.id === playerId)
  useEffect(() => {
    if (!listed) return
    let cancelled = false
    ;(async () => {
      const ctx = await fetchPlayerContext(playerId, GAME_TYPE)
      if (cancelled) return
      setNext(ctx.next)
      const chosen = addrOpp && addrOpp !== team ? addrOpp : (ctx.next?.opp ?? null)
      const [recent, season, meetings] = await Promise.all([
        fetchRecent(playerId, GAME_TYPE),
        fetchSeason(playerId),
        chosen ? fetchMeetings(playerId, GAME_TYPE, chosen) : Promise.resolve(null),
      ])
      if (cancelled) return
      setOppUsed(chosen)
      setViews({
        last10: [...recent.games].reverse().map(fromRecent), // the route gives oldest first; the page keeps newest first
        season: seasonGames(season, GAME_TYPE),
        opponent: meetings ? meetings.games.map(fromMeeting) : [],
      })
    })().catch((e) => !cancelled && setError(errorText(e)))
    return () => {
      cancelled = true
    }
  }, [playerId, listed, attempt, addrOpp, team])

  const look = teamLook(team)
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

  const notNext = !!selected.game && !!next && selected.game.id !== next.id
  const playerName = players?.find((pl) => pl.id === playerId)?.name ?? ''
  const shown = useMemo(() => (views ? filterViews(views, filter) : null), [views, filter])

  return (
    <div className="relative isolate min-h-screen px-6 pt-8 pb-14" style={rootStyle}>
      {look.wash !== 'none' && <div aria-hidden className="pointer-events-none fixed inset-0 -z-10" style={{ backgroundImage: look.wash }} />}
      <CourtBackground key={team} />
      <div className="mx-auto flex max-w-[1200px] flex-col gap-[26px]">
        <header className="flex flex-wrap items-center justify-between gap-4">
          <div className="flex flex-col gap-0.5">
            <div className="text-[22px] font-semibold tracking-tight" style={{ fontFamily: 'var(--display)' }}>
              Predictions
            </div>
            <div className="text-[13px] text-(--muted)">
              What a player's past games say about his next game. A baseline built from past games, not a forecast model yet.
            </div>
          </div>
          <PageSwitch page="predictions" team={team} player={playerId} game={selected.gameId} />
        </header>

        <div className="flex flex-wrap items-end gap-4">
          <label className="flex max-w-80 min-w-56 flex-1 flex-col gap-1.5">
            <span className={labelClass}>1. Team</span>
            <select className={selectClass} value={team} disabled={!teams} onChange={(e) => chooseTeam(e.target.value)}>
              {!teams && <option value="">Loading teams...</option>}
              {teams?.map((x) => (
                <option key={x.team} value={x.team}>
                  {teamLabel(x.team)}
                </option>
              ))}
            </select>
          </label>
          <label className="flex max-w-80 min-w-56 flex-1 flex-col gap-1.5">
            <span className={labelClass}>2. Player</span>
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

        <SelectedGame
          game={selected.game}
          unavailable={selected.unavailable}
          team={team}
          opp=""
          extra={notNext && next ? `Only the next game can be forecast. The figures below are for ${teamLabel(team)} against ${teamLabel(next.opp)} on ${shortDate(next.date)}, not the selected game.` : undefined}
          switchTo={notNext && next ? { label: 'Select the next game instead', onClick: () => selected.choose(next.id) } : undefined}
          onClear={selected.clear}
        />

        <div aria-live="polite" className="flex flex-col gap-3">
          {moved.notice && <div className="rounded-xl border border-(--border) bg-(--panel) px-4 py-3 text-sm" role="status">{moved.notice}</div>}
          {moved.missing && <div className="rounded-xl border border-(--warnBorder) bg-(--warnBg) px-4 py-3 text-sm text-(--warnText)" role="alert">{missingText(team)}</div>}
          {error && (
            <div className="flex max-w-3xl flex-wrap items-center gap-3 rounded-xl border border-(--warnBorder) bg-(--warnBg) px-4 py-3 text-sm text-(--warnText)" role="alert">
              <span>{error}</span>
              <button type="button" onClick={() => { setError(''); setAttempt((n) => n + 1) }} className="min-h-11 cursor-pointer rounded-full border border-(--warnBorder) px-4 font-semibold">
                Try again
              </button>
            </div>
          )}
          {!error && !views && !moved.absent && <div className="text-sm text-(--muted)">Loading... the database may be waking up, which can take up to a minute.</div>}
        </div>

        {views && shown && (
          <div key={playerId} className="stagger contents">
            <section className="flex flex-col gap-2 rounded-[18px] border border-(--border) bg-(--panel) p-5" style={panelStyle}>
              <div className="text-xs font-semibold tracking-widest text-(--accent) uppercase">Next game</div>
              <h1 className="m-0 text-[32px] leading-[1.1] font-semibold tracking-tight" style={{ fontFamily: 'var(--display)' }}>
                {playerName}
              </h1>
              {next ? (
                <>
                  <div className="text-[15px] font-semibold">{shortDate(next.date)}</div>
                  <ul className="m-0 flex list-none flex-wrap gap-2 p-0">
                    {nextGameFacts(next).map((f) => (
                      <li key={f} className="rounded-full border border-(--pillBorder) bg-(--pill) px-3 py-1 text-[13px] font-semibold text-(--pillText)">
                        {f}
                      </li>
                    ))}
                  </ul>
                  {oppUsed && next.opp !== oppUsed && (
                    <div className="text-[13px] text-(--muted)">
                      The last row is his last 10 against {oppUsed}, the opponent you chose. His next game is against {next.opp}.
                    </div>
                  )}
                </>
              ) : (
                <div className="text-[15px] text-(--muted)">No game on the schedule yet for this team, so there is no next matchup to look at.</div>
              )}
            </section>
            <OutlookHeadline
              views={views}
              shown={shown}
              filter={filter}
              name={playerName}
              filters={<OutlookFilters filter={filter} onChange={setFilter} />}
              opp={oppUsed}
              pickFor={
                next
                  ? (stat, base) => {
                      const k = PICK_STATS.find((x) => x.key === stat)?.key
                      return k ? <AddPick key={`${playerId}-${k}`} stat={k} base={base} next={next} playerId={playerId} playerName={playerName} team={team} /> : null
                    }
                  : undefined
              }
            />
            <OutlookTable views={views} shown={shown} filter={filter} opp={oppUsed} />
            <OutlookCharts views={views} shown={shown} filter={filter} opp={oppUsed} />
          </div>
        )}
      </div>
    </div>
  )
}
