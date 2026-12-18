import { useEffect, useState } from 'react'
import { fetchForm, fetchLog, fetchMeetings, fetchRecent, fetchSeason } from '../api.ts'
import { CARD_STATS, LABELS, dateWithYear, shortDate } from '../lib/format.ts'
import { DEFAULT_VIEW, LOG_VIEWS, type LogView } from '../lib/gamelog.ts'
import { GAME_TYPE_OPTIONS, formNotices, gamesWord } from '../lib/gameType.ts'
import { meetingGames, meetingsWindowLabel, sparkFromMeeting, statFromGames } from '../lib/oppCards.ts'
import { pillClass, pillStyle } from '../lib/styles.ts'
import { TEAM_IDS } from '../lib/teams.ts'
import type { FormResult, GameType, LogGame, Meetings, Recent, Season } from '../types.ts'
import { CombosTable } from './CombosTable.tsx'
import { GameLog } from './GameLog.tsx'
import { MeetingsPanel } from './Meetings.tsx'
import { Scorecard } from './Scorecard.tsx'
import { SeasonGrid } from './SeasonGrid.tsx'

const ALL_TEAMS = Object.keys(TEAM_IDS).sort()
const errorText = (e: unknown): string => (e instanceof Error ? e.message : 'Something went wrong.')
const warn = 'rounded-xl border border-(--warnBorder) bg-(--warnBg) px-4 py-3 text-sm text-(--warnText)'

type Props = { playerId: string; name: string; team: string; opp: string; onOpp: (code: string) => void }

/**
 * Everything the Players page showed before the matchup view, kept behind "Show details": the last-10 ranges, box scores, the season
 * chart, meetings with an opponent and the combined stats, with its own regular season / playoffs toggle.
 */
export function PlayerDetails({ initialType, ...props }: Props & { initialType: GameType }) {
  const [gameType, setGameType] = useState<GameType>(initialType)
  return (
    <div className="flex flex-col gap-[26px]">
      <div className="flex items-center gap-2" role="group" aria-label="Game type">
        {GAME_TYPE_OPTIONS.map((o) => (
          <button key={o.key} type="button" aria-pressed={o.key === gameType} className={pillClass} style={pillStyle(o.key === gameType)} onClick={() => setGameType(o.key)}>
            {o.label}
          </button>
        ))}
      </div>
      <Body key={gameType} gameType={gameType} {...props} />
    </div>
  )
}

function Body({ playerId, name, team, opp, onOpp, gameType }: Props & { gameType: GameType }) {
  const [form, setForm] = useState<FormResult | null>(null)
  const [season, setSeason] = useState<Season | null>(null)
  const [recent, setRecent] = useState<Recent | null>(null) // the games behind the lines under the scorecards
  const [view, setView] = useState<LogView>(DEFAULT_VIEW) // the six average cards (default) or the box scores
  const [log, setLog] = useState<LogGame[] | null>(null) // the last 15 games for the box-score table
  const [logError, setLogError] = useState('')
  const [met, setMet] = useState<{ opp: string; meetings: Meetings | null; error: string }>({ opp: '', meetings: null, error: '' })
  const [cardsMode, setCardsMode] = useState<'recent' | 'opp'>('opp') // which games the cards are made from, once an opponent is set
  const [seasonError, setSeasonError] = useState('')
  const [error, setError] = useState('')
  const [attempt, setAttempt] = useState(0) // bumped by "Try again"

  useEffect(() => {
    let cancelled = false
    fetchForm(playerId, gameType)
      .then((f) => !cancelled && setForm(f))
      .catch((e) => !cancelled && setError(errorText(e)))
    // The lines under the cards are an extra: if this fails the cards still show.
    fetchRecent(playerId, gameType)
      .then((r) => !cancelled && setRecent(r))
      .catch(() => !cancelled && setRecent({ games: [] }))
    fetchLog(playerId, gameType)
      .then((r) => !cancelled && setLog(r.games))
      .catch((e) => !cancelled && setLogError(errorText(e)))
    fetchSeason(playerId)
      .then((s) => !cancelled && setSeason(s))
      .catch((e) => !cancelled && setSeasonError(errorText(e)))
    return () => {
      cancelled = true
    }
  }, [playerId, gameType, attempt])

  // The games against the chosen opponent. Only the meetings panel is affected if this fails.
  useEffect(() => {
    if (!opp) return
    let cancelled = false
    fetchMeetings(playerId, gameType, opp)
      .then((m) => !cancelled && setMet({ opp, meetings: m, error: '' }))
      .catch((e) => !cancelled && setMet({ opp, meetings: null, error: errorText(e) }))
    return () => {
      cancelled = true
    }
  }, [opp, playerId, gameType, attempt])

  function chooseOpp(code: string) {
    setCardsMode('opp')
    onOpp(code)
  }

  const meetings = met.opp === opp ? met.meetings : null // never show the last opponent's games under the new one
  const meetingsError = met.opp === opp ? met.error : ''
  const data = form && !('none' in form) ? form : null
  const p = data?.player
  const words = gamesWord(gameType)
  const oppNow = opp && p && opp !== p.team ? opp : ''
  const meetList = meetingGames(oppNow ? meetings : null)
  const oppCards = !!oppNow && cardsMode === 'opp' && meetList.length > 0
  const meetStats = (key: string) => (oppCards ? statFromGames(meetList.map((g) => g.stats[key as keyof typeof g.stats] ?? null), key, data?.stats[key]?.seasonMean ?? null) : null)
  const chosenName = name || 'This player'

  if (error) {
    return (
      <div className={`flex max-w-3xl flex-wrap items-center gap-3 ${warn}`} role="alert">
        <span>{error}</span>
        <button type="button" onClick={() => { setError(''); setAttempt((n) => n + 1) }} className="min-h-11 cursor-pointer rounded-full border border-(--warnBorder) px-4 font-semibold">
          Try again
        </button>
      </div>
    )
  }
  if (form && 'none' in form) return <div className="text-[15px] text-(--muted)">{chosenName} has no playoff games on record. Switch back to Regular season.</div>
  if (!p || !data) return <div className="text-sm text-(--muted)">Loading the details...</div>

  return (
    <div className="stagger contents">
      <section className="flex flex-col gap-1.5">
        <div className="text-xs font-semibold tracking-widest text-(--accent) uppercase">
          {oppCards ? `Player level · last ${meetList.length} ${meetList.length === 1 ? 'meeting' : 'meetings'} vs ${oppNow}` : `Player level · last ${p.l10Games} ${words}`}
        </div>
        <div className="text-[15px] text-(--muted)">
          {oppCards
            ? `Last ${meetList.length} ${meetList.length === 1 ? 'meeting' : 'meetings'} vs ${oppNow} · ${dateWithYear(meetList[0].date)} to ${dateWithYear(meetList[meetList.length - 1].date)} · ${p.totalGames} ${words} in the data`
            : `Last ${p.l10Games} ${words} played · ${shortDate(p.l10FirstDate)} to ${shortDate(p.lastGameDate)} · ${p.totalGames} ${words} in the data`}
        </div>
        {formNotices(p, gameType).map((n) => (
          <div key={n} className={`mt-1.5 max-w-3xl ${warn}`}>
            {n}
          </div>
        ))}
      </section>

            <div className="flex flex-wrap items-center gap-2" role="group" aria-label="View">
              {LOG_VIEWS.map((v) => (
                <button key={v.key} type="button" aria-pressed={v.key === view} className={pillClass} style={pillStyle(v.key === view)} onClick={() => setView(v.key)}>
                  {v.label}
                </button>
              ))}
            </div>

            {view === 'cards' && oppNow && (
              <div className="flex flex-wrap items-center gap-2" role="group" aria-label="Games the cards are made from">
                <button type="button" aria-pressed={!oppCards} className={pillClass} style={pillStyle(!oppCards)} onClick={() => setCardsMode('recent')}>
                  Recent form
                </button>
                <button
                  type="button"
                  aria-pressed={oppCards}
                  className={pillClass}
                  style={pillStyle(oppCards)}
                  disabled={!!meetings && meetList.length === 0}
                  onClick={() => setCardsMode('opp')}
                >
                  vs {oppNow}
                  {meetings ? ` · last ${meetList.length} ${meetList.length === 1 ? 'meeting' : 'meetings'}` : ' · loading'}
                </button>
                {meetings && meetList.length === 0 && <span className="text-xs text-(--muted)">No games against {oppNow} on record for {chosenName}, so the cards show his recent form.</span>}
              </div>
            )}

            {view === 'log' ? (
              <GameLog games={log} error={logError} gamesWord={words} />
            ) : (
              <div className="cards grid grid-cols-[repeat(auto-fit,minmax(min(340px,100%),1fr))] gap-4">
                {CARD_STATS.map((key) => (
                  <Scorecard
                    key={`${key}-${oppCards ? 'opp' : 'recent'}`}
                    label={LABELS[key]}
                    stat={meetStats(key) ?? data.stats[key]}
                    statKey={key}
                    games={oppCards ? meetList.length : p.l10Games}
                    seasonLabel={p.seasonLabel}
                    recent={oppCards ? meetList.map(sparkFromMeeting) : (recent?.games ?? null)}
                    windowLabel={oppCards ? meetingsWindowLabel(meetList.length, oppNow) : undefined}
                  />
                ))}
              </div>
            )}

            {view === 'cards' && (
              <div className="flex flex-wrap items-center gap-5 text-[13px] text-(--muted)">
                <span className="inline-flex items-center gap-2">
                  <span className="inline-block size-3.5 rounded-full bg-(--dot)" />
                  average of these games
                </span>
                <span className="inline-flex items-center gap-2">
                  <span className="inline-block h-[18px] w-[3px] bg-(--median)" />
                  median (the middle game)
                </span>
                <span className="inline-flex items-center gap-2">
                  <span className="inline-block h-3 w-7 rounded-md bg-(--band)" />
                  middle 80% of games
                </span>
                <span className="inline-flex items-center gap-2">
                  <span className="inline-block h-0.5 w-7 bg-(--whisker)" />
                  lowest to highest game
                </span>
              </div>
            )}

            {seasonError ? (
              <div className="rounded-xl border border-(--warnBorder) bg-(--warnBg) px-4 py-3 text-sm text-(--warnText)" role="alert">
                The season chart could not load: {seasonError}
              </div>
            ) : (
              <SeasonGrid season={season} team={team} gameType={gameType} playerId={playerId} opp={cardsMode === 'opp' ? oppNow : ''} />
            )}

            <MeetingsPanel
              opponents={ALL_TEAMS.filter((t) => t !== p.team)}
              opp={opp === p.team ? '' : opp}
              onOpp={chooseOpp}
              meetings={meetings}
              error={meetingsError}
              gameType={gameType}
              gamesWord={words}
            />

            <CombosTable stats={data.stats} />
      <p className="m-0 max-w-3xl text-xs leading-normal text-(--muted)">
        Each figure describes the player&apos;s own recent games as a distribution. It is not a prediction.
      </p>
    </div>
  )
}
