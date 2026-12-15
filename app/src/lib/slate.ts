import type { SideContext, SlateAverage, SlateGame } from '../types.ts'
import { ordinal } from './context.ts'

/** The schedule's dates are US dates, so "today" is today's date in US Eastern time, wherever the viewer is. Written YYYY-MM-DD. */
export function easternDate(now: Date = new Date()): string {
  const parts = new Intl.DateTimeFormat('en-US', { timeZone: 'America/New_York', year: 'numeric', month: '2-digit', day: '2-digit' }).formatToParts(now)
  const get = (t: string) => parts.find((p) => p.type === t)?.value ?? ''
  return `${get('year')}-${get('month')}-${get('day')}`
}

/** A real calendar date written YYYY-MM-DD. */
export function isIsoDate(v: string): boolean {
  if (!/^\d{4}-\d{2}-\d{2}$/.test(v)) return false
  const d = new Date(`${v}T00:00:00Z`)
  return !Number.isNaN(d.getTime()) && d.toISOString().slice(0, 10) === v
}

/** The date a number of days before or after (calendar arithmetic, so clock changes cannot skip or repeat a day). */
export function shiftDate(iso: string, days: number): string {
  const d = new Date(`${iso}T00:00:00Z`)
  d.setUTCDate(d.getUTCDate() + days)
  return d.toISOString().slice(0, 10)
}

/** "Sat, Nov 14", with "Yesterday", "Today" or "Tomorrow" in front when it is one of those. */
export function dateHeading(iso: string, today: string): string {
  const text = new Intl.DateTimeFormat('en-US', { timeZone: 'UTC', weekday: 'short', month: 'short', day: 'numeric' }).format(new Date(`${iso}T12:00:00Z`))
  if (iso === today) return `Today · ${text}`
  if (iso === shiftDate(today, -1)) return `Yesterday · ${text}`
  if (iso === shiftDate(today, 1)) return `Tomorrow · ${text}`
  return text
}

/** The words under a game: the result once it is final, otherwise that it has not been played. */
export function gameStatus(g: SlateGame): string {
  if (!g.isFinal || g.homePts === null || g.awayPts === null) return 'Not played yet'
  return 'Final'
}

/** Which side won: null until the game is final. */
export function winner(g: SlateGame): 'home' | 'away' | null {
  if (!g.isFinal || g.homeWon === null) return null
  return g.homeWon ? 'home' : 'away'
}

/** The sentence shown when a date has no games of the chosen type. */
export function emptyText(iso: string, today: string, regular: boolean): string {
  const kind = regular ? 'regular-season' : 'playoff'
  return `No ${kind} games on ${dateHeading(iso, today).replace(/^[A-Za-z]+ · /, '')}. Use the arrows to look at another day.`
}

/** A small label under a team: a plain fact about its schedule going into the game. `tone` is 'warn' for the tiring ones. */
export type Chip = { key: string; label: string; tone: 'warn' | 'good' | 'info' }

// Thresholds, in one place: 3+ days off is "rested", a rest edge of 2+ days is worth a label, 3rd+ game of a trip is a trip.
export const RESTED_DAYS = 3
export const REST_EDGE_DAYS = 2
export const ROAD_TRIP_GAME = 3

/**
 * The chips for one team: back-to-back, the stronger crowded stretch (3 in 4 nights, else 4 in 6), rested (3+ days off),
 * road stretch (away team only, 3rd straight road game or later), and rest edge (only on the MORE rested team, 2+ days more than the opponent).
 * Facts only, no claim about who will win. A team with nothing unusual gets none, and no context at all gets none.
 */
export function chipsFor(c: SideContext | null, isHome: boolean): Chip[] {
  if (!c) return []
  const chips: Chip[] = []
  if (c.isB2b) chips.push({ key: 'b2b', label: 'Back-to-back', tone: 'warn' })
  // "3rd game in 4 nights": the count includes this game (the data's own count; the plain "3 in 4" if it is missing)
  if (c.is3In4) chips.push({ key: 'crowded', label: c.gamesIn4 ? `${ordinal(c.gamesIn4)} game in 4 nights` : '3 in 4 nights', tone: 'warn' })
  else if (c.is4In6) chips.push({ key: 'crowded', label: c.gamesIn6 ? `${ordinal(c.gamesIn6)} game in 6 nights` : '4 in 6 nights', tone: 'warn' })
  if (c.daysRest !== null && c.daysRest >= RESTED_DAYS) chips.push({ key: 'rested', label: `Rested · ${c.daysRest} days`, tone: 'good' })
  if (!isHome && c.stintGame !== null && c.stintGame >= ROAD_TRIP_GAME) chips.push({ key: 'trip', label: `${ordinal(c.stintGame)} straight road game`, tone: 'info' })
  if (c.restEdge !== null && c.restEdge >= REST_EDGE_DAYS) chips.push({ key: 'edge', label: `Rest edge +${c.restEdge}`, tone: 'good' })
  return chips
}

/** The line under a team's name: its season averages, "scores 110.0 · allows 105.3". Null when there is no figure (no games yet). */
export function averagesText(a: SlateAverage | undefined): string | null {
  if (!a || a.pts === null || a.allowed === null) return null
  return `scores ${a.pts.toFixed(1)} · allows ${a.allowed.toFixed(1)}`
}

/** The hover text for that line: which games it is made from. */
export function averagesTitle(a: SlateAverage | undefined): string {
  if (!a || a.games === 0) return 'No games yet'
  return `Average points per game over ${a.games} game${a.games === 1 ? '' : 's'}${a.seasonLabel ? ` in ${a.seasonLabel}` : ''}`
}

// ---- the "why" line under a game that has not been played

/** Ranks need a few games behind them; a team with fewer is left out of the ranking and the line says nothing. */
export const WHY_MIN_GAMES = 5
/** An offense-vs-defense gap of at least this many places (of 30) is called out as a mismatch; below it the line says the matchup is balanced. */
export const WHY_NOTABLE_GAP = 8

/** "Spurs", "Trail Blazers": the team name without its city (every NBA nickname is one word except Trail Blazers). */
export function nickname(fullName: string): string {
  if (fullName.endsWith('Trail Blazers')) return 'Trail Blazers'
  return fullName.split(' ').at(-1) ?? fullName
}

/** 1 = best. Offense: most points scored. Defense: fewest points allowed. A tie shares the better place. Only teams with enough games count. */
function rankings(averages: Record<string, SlateAverage>) {
  const teams = Object.entries(averages).filter(([, a]) => a.games >= WHY_MIN_GAMES && a.pts !== null && a.allowed !== null)
  const place = (code: string, value: number, better: (a: number, b: number) => boolean, pick: (a: SlateAverage) => number) =>
    1 + teams.filter(([c, a]) => c !== code && better(pick(a), value)).length
  return {
    n: teams.length,
    offense: (code: string) => { const a = averages[code]; return teams.some(([c]) => c === code) && a.pts !== null ? place(code, a.pts, (x, y) => x > y, (t) => t.pts as number) : null },
    defense: (code: string) => { const a = averages[code]; return teams.some(([c]) => c === code) && a.allowed !== null ? place(code, a.allowed, (x, y) => x < y, (t) => t.allowed as number) : null },
  }
}

export type WhyLine = { lead: string; text: string }

/**
 * One plain sentence about how the two teams' scoring lines up, from season averages (facts, not a forecast): the offense with the
 * biggest edge over the opposing defense. The gap is how many places better the offense ranks than the defense it meets. Null for a
 * finished game, or when either team has too few games to rank.
 */
export function whyLine(g: SlateGame, averages: Record<string, SlateAverage>): WhyLine | null {
  if (g.isFinal) return null
  const r = rankings(averages)
  const sides = [
    { off: g.away, def: g.home, offName: g.awayName, defName: g.homeName },
    { off: g.home, def: g.away, offName: g.homeName, defName: g.awayName },
  ].flatMap((s) => {
    const o = r.offense(s.off)
    const d = r.defense(s.def)
    return o === null || d === null ? [] : [{ ...s, o, d, gap: d - o }]
  })
  if (sides.length < 2) return null
  const best = sides.reduce((a, b) => (b.gap > a.gap ? b : a))
  const pts = averages[best.off].pts as number
  const allowed = averages[best.def].allowed as number
  const text = `The ${nickname(best.offName)}' offense ranks ${ordinal(best.o)} of ${r.n} (${pts.toFixed(1)} a game); the ${nickname(best.defName)}' defense ranks ${ordinal(best.d)} (allows ${allowed.toFixed(1)}).`
  return { lead: best.gap >= WHY_NOTABLE_GAP ? 'Offense vs defense.' : 'Balanced scoring matchup.', text }
}
