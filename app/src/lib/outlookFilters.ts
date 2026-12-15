import { summarize, type OutlookGame, type OutlookStat, type Summary, type ViewKey, type Views } from './outlook.ts'

/**
 * The Predictions page's filters. They change the GAMES SHOWN (the range, average, dots and table), never the baseline: the baseline
 * is the figure docs/ml-contract.md defines and the prediction log records, so it is always built from the unfiltered last 10 and season.
 *
 * Span: 'total' is all of this season's games; a number is that many of his latest games. Where: home, away or all.
 * Home or away is applied FIRST, then the count: "last 5 away" is his last five away games, not the away games among his last five.
 */
export type Span = 'total' | 3 | 5 | 10
export type Where = 'all' | 'home' | 'away'
export type GameFilter = { span: Span; where: Where }

export const DEFAULT_FILTER: GameFilter = { span: 10, where: 'all' }
export const SPANS: { key: Span; label: string }[] = [
  { key: 'total', label: 'Total' },
  { key: 3, label: 'Last 3' },
  { key: 5, label: 'Last 5' },
  { key: 10, label: 'Last 10' },
]
export const WHERES: { key: Where; label: string }[] = [
  { key: 'all', label: 'All games' },
  { key: 'home', label: 'Home' },
  { key: 'away', label: 'Away' },
]

/** Below this many games a range and average are not worth showing ("only 2 games"). */
export const MIN_SHOWN = 3

const newestFirst = (a: OutlookGame, b: OutlookGame) => (a.date === b.date ? (a.id < b.id ? 1 : -1) : a.date < b.date ? 1 : -1)

export const whereFilter = (games: OutlookGame[], where: Where): OutlookGame[] =>
  where === 'all' ? games : games.filter((g) => (where === 'home' ? g.isHome : !g.isHome))

/**
 * The games to show. Row one is the chosen selection (this season, or his latest N, from his last 10 and this season together so that
 * "last 5 away" can reach back past his last 10); the season and vs-opponent rows follow the home/away choice. The default (last 10,
 * all games) is exactly what the page showed before the filters existed.
 */
export function filterViews(views: Views, f: GameFilter): Views {
  const season = whereFilter(views.season, f.where)
  let selection: OutlookGame[]
  if (f.span === 'total') {
    selection = season
  } else {
    const pool = new Map<string, OutlookGame>()
    for (const g of [...views.last10, ...views.season]) pool.set(g.id, g)
    selection = whereFilter([...pool.values()].sort(newestFirst), f.where).slice(0, f.span)
  }
  return { last10: selection, season, opponent: whereFilter(views.opponent, f.where) }
}

const whereText = (w: Where): string => (w === 'all' ? '' : ` ${w}`)

/** The name of the selection, e.g. "Last 5 away" or "Total". */
export const selectionLabel = (f: GameFilter): string => `${f.span === 'total' ? 'Total' : `Last ${f.span}`}${whereText(f.where)}`

/** The names of the three rows for the table and charts. `short` fits the chart's narrow label column. */
export function rowLabels(f: GameFilter, opp: string | null, short = false): Record<ViewKey, string> {
  const w = whereText(f.where)
  return {
    last10: selectionLabel(f),
    season: `${short ? 'Season' : 'This season'}${w}`,
    opponent: `${short ? 'vs' : 'Last 10 vs'} ${opp ?? 'opponent'}${w}`,
  }
}

/** "only 2 games", "no games", or null when there are enough games to show a range. */
export function thinNote(n: number): string | null {
  if (n === 0) return 'no games'
  return n < MIN_SHOWN ? `only ${n} ${n === 1 ? 'game' : 'games'}` : null
}

// ---- the words on the page

/** How steady a stat is: the typical miss as a share of the baseline. Under 25% steady, up to 50% moderate, over that swingy. */
export type Confidence = 'steady' | 'moderate' | 'swingy' | 'limited history'
export const STEADY_BELOW = 0.25
export const SWINGY_ABOVE = 0.5
export const MIN_GAMES_FOR_CONFIDENCE = 5

export function confidence(base: number | null, miss: number, games: number): Confidence | null {
  if (base === null) return null
  if (games < MIN_GAMES_FOR_CONFIDENCE) return 'limited history'
  if (base <= 0) return 'swingy'
  const share = miss / base
  return share < STEADY_BELOW ? 'steady' : share <= SWINGY_ABOVE ? 'moderate' : 'swingy'
}

/** "about 25 points, 3 rebounds, 6 assists in about 36 minutes", or null with no baseline. */
export function headlineSentence(name: string, base: Record<'pts' | 'reb' | 'ast' | 'minutes', number | null>): string | null {
  if (base.pts === null) return null
  const part = (v: number | null, one: string, many: string) => (v === null ? null : `${Math.round(v)} ${Math.round(v) === 1 ? one : many}`)
  const bits = [part(base.pts, 'point', 'points'), part(base.reb, 'rebound', 'rebounds'), part(base.ast, 'assist', 'assists')].filter(Boolean)
  const mins = base.minutes === null ? '' : ` in about ${Math.round(base.minutes)} minutes`
  return `${name}: about ${bits.join(', ')}${mins}.`
}

/** The form line: only when his last-10 points average is at least 10% (and 1 point) above or below his season average. */
export const FORM_SHARE = 0.1
export function formLine(last10: Summary | null, season: Summary | null): string | null {
  if (!last10 || !season || last10.n < 5 || season.n < 10 || season.avg <= 0) return null
  const d = last10.avg - season.avg
  if (Math.abs(d) < 1 || Math.abs(d) / season.avg < FORM_SHARE) return null
  return `Running ${d > 0 ? 'hot' : 'cold'}: ${Math.round(last10.avg)} points over his last 10 vs ${Math.round(season.avg)} for the season.`
}

/** Hot or cold for one tile: the selection's average against his full-season average. Needs 10%, and half a unit, so tiny stats do not flicker. */
export type Trend = { direction: 'hot' | 'cold'; delta: number }
export function trend(shown: Summary | null, season: Summary | null): Trend | null {
  if (!shown || !season || shown.n < MIN_SHOWN || season.n < MIN_GAMES_FOR_CONFIDENCE || season.avg <= 0) return null
  const d = shown.avg - season.avg
  if (Math.abs(d) < 0.5 || Math.abs(d) / season.avg < FORM_SHARE) return null
  return { direction: d > 0 ? 'hot' : 'cold', delta: d }
}

/** Everything one tile needs from the filter. */
export function tileView(shown: Views, views: Views, stat: OutlookStat) {
  const sel = summarize(shown.last10, stat)
  return { sel, n: shown.last10.length, thin: thinNote(shown.last10.length), trend: trend(sel, summarize(views.season, stat)) }
}
