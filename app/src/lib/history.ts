// The arithmetic of question one, "how has this player been doing?": the last N games against the season average, from one
// history (newest first). Season averages include the recent games that belong to that season. Pure, so it is easy to test.

export type HistoryStat = 'minutes' | 'pts' | 'fg3m' | 'reb' | 'ast'
export type HistoryGame = { id: string; date: string; team: string; opp: string; isHome: boolean; seasonLabel: string; stats: Record<HistoryStat, number | null> }
export type History = { before: string | null; seasonLabel: string | null; dataThrough: string | null; games: HistoryGame[] }

export const WINDOWS = [5, 10, 20] as const
export const DEFAULT_WINDOW = 10
export const HISTORY_ORDER: HistoryStat[] = ['pts', 'minutes', 'fg3m', 'reb', 'ast'] // points and minutes lead

export type Line = { stat: HistoryStat; recent: number | null; season: number | null; diff: number | null }
export type Summary = {
  games: number // games in the window (fewer than asked when the player has not played that many)
  firstDate: string | null
  lastDate: string | null
  borrowed: number // window games from an earlier season
  seasonGames: number // games of "this season" before the cutoff
  outsideWindow: number // season games that are not in the window: with none, window and season are the same games
  lines: Line[]
}

const mean = (games: HistoryGame[], stat: HistoryStat): number | null => {
  const values = games.map((g) => g.stats[stat]).filter((v): v is number => v !== null)
  return values.length ? values.reduce((a, b) => a + b, 0) / values.length : null
}

export function summarize(history: History, window: number): Summary {
  const recent = history.games.slice(0, window)
  const season = history.games.filter((g) => g.seasonLabel === history.seasonLabel)
  const inSeason = recent.filter((g) => g.seasonLabel === history.seasonLabel).length
  return {
    games: recent.length,
    firstDate: recent.length ? recent[recent.length - 1].date : null,
    lastDate: recent.length ? recent[0].date : null,
    borrowed: recent.length - inSeason,
    seasonGames: season.length,
    outsideWindow: season.length - inSeason,
    lines: HISTORY_ORDER.map((stat) => {
      const r = mean(recent, stat)
      const s = mean(season, stat)
      return { stat, recent: r, season: s, diff: r !== null && s !== null ? r - s : null }
    }),
  }
}

// ---- what the page says about those numbers ----
export const STAT_NAMES: Record<HistoryStat, string> = { pts: 'Points', minutes: 'Minutes', fg3m: 'Threes made', reb: 'Rebounds', ast: 'Assists' }
export const MIN_GAMES = 5 // fewer games than this in the window, in the season, or in the season outside the window: no verdict
export const PTS_GAP = 1 // a smaller difference reads as "about the same"
export const MINUTES_GAP = 2

const round1 = (v: number) => Math.round(v * 10) / 10
export const oneDecimal = (v: number | null) => (v === null ? '-' : round1(v).toFixed(1))
/** "+2.1", "−2.1" or "0.0": the sign is a symbol, so it does not depend on color. */
export function signed(v: number | null): string {
  if (v === null) return '-'
  const r = round1(v)
  return r > 0 ? `+${r.toFixed(1)}` : r < 0 ? `−${Math.abs(r).toFixed(1)}` : '0.0'
}

/** Why no "above" or "below" is claimed, or '' when the comparison is fair to make. */
export function noVerdictReason(s: Summary): string {
  if (s.games < MIN_GAMES) return `Only ${s.games} ${s.games === 1 ? 'game is' : 'games are'} on record here, too few to call a change.`
  if (s.seasonGames === 0) return 'No games yet this season, so there is no season average to compare with.'
  if (s.seasonGames < MIN_GAMES) return `Only ${s.seasonGames} ${s.seasonGames === 1 ? 'game' : 'games'} so far this season, too few to compare with.`
  if (s.outsideWindow < MIN_GAMES) return 'These games are nearly the whole season so far, so there is nothing to compare them with yet.'
  return ''
}

const against = (diff: number, gap: number, season: number) => {
  const d = round1(diff)
  return Math.abs(d) < gap ? `about the same as the season average of ${oneDecimal(season)}` : `${Math.abs(d).toFixed(1)} ${d > 0 ? 'above' : 'below'} the season average of ${oneDecimal(season)}`
}

/** The answer to "how has this player been doing?": a sentence about points, one about minutes, and the reason when no change is claimed. */
export function headline(s: Summary): string[] {
  if (s.games === 0) return ['No regular-season games on record before this date.']
  const line = (stat: HistoryStat) => s.lines.find((l) => l.stat === stat)!
  const pts = line('pts')
  const min = line('minutes')
  const over = `the last ${s.games === 1 ? 'game' : `${s.games} games`}`
  const reason = noVerdictReason(s)
  if (reason) return [`${oneDecimal(pts.recent)} points and ${oneDecimal(min.recent)} minutes a game over ${over}.`, reason]
  return [
    `${oneDecimal(pts.recent)} points a game over ${over}, ${against(pts.diff!, PTS_GAP, pts.season!)}.`,
    `${oneDecimal(min.recent)} minutes a game, ${against(min.diff!, MINUTES_GAP, min.season!)}.`,
  ]
}

const plain = (s: string) => s.normalize('NFD').replace(/\p{Diacritic}/gu, '').toLowerCase()

/** Players whose name holds every word typed, accents ignored ("doncic" finds Dončić); names that start with it first. */
export function findPlayers<T extends { name: string }>(players: T[], query: string, limit = 8): T[] {
  const words = plain(query).split(/\s+/).filter(Boolean)
  if (words.join('').length < 2) return []
  const starts = (p: T) => (plain(p.name).startsWith(words[0]) ? 0 : 1)
  return players.filter((p) => words.every((w) => plain(p.name).includes(w))).sort((a, b) => starts(a) - starts(b)).slice(0, limit)
}
