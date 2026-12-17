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
