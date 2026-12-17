// What the player pages do with a selection carried in the address: never swap an explicitly chosen player for another one, and
// say plainly how the selected game relates to what is on screen. Pure helpers, so they are easy to test.
import { teamLabel, shortDate } from './format.ts'

export type GameInfo = { id: string; date: string; home: string; away: string; gameType: string; isFinal: boolean }

/** Which player to show from a team's list. With none chosen, the list's first. A chosen player is kept even when the list does not have them (`missing`). */
export function keepPlayer(current: string, list: { id: string }[]): { playerId: string; missing: boolean } {
  if (!current) return { playerId: list[0]?.id ?? '', missing: false }
  return { playerId: current, missing: !list.some((p) => p.id === current) }
}

/** The other team in the game, or '' when `team` is not playing in it. */
export function opponentIn(game: GameInfo | null, team: string): string {
  if (!game) return ''
  return game.home === team ? game.away : game.away === team ? game.home : ''
}

export const gameTitle = (g: GameInfo): string => `${g.away} at ${g.home} · ${shortDate(g.date)}`

/** The sentences shown under the selected game: whether the team plays in it, and whether a different opponent is being compared. */
export function gameNotes(game: GameInfo, team: string, opp: string): string[] {
  const other = opponentIn(game, team)
  if (!other) return [`${teamLabel(team)} does not play in this game, so the page is not tied to it.`]
  if (opp && opp !== other) return [`You are comparing against ${teamLabel(opp)}. The selected game is against ${teamLabel(other)}.`]
  return []
}

/** The label for an opponent picked by hand when no game is selected, so it is not read as the next game. '' when there is nothing to say. */
export function comparisonText(opp: string, gameOpp: string): string {
  if (!opp || opp === gameOpp) return ''
  return `Comparison: you chose ${teamLabel(opp)}. ${gameOpp ? `The next game is against ${teamLabel(gameOpp)}.` : 'This is not a scheduled game.'}`
}

export const movedText = (name: string, team: string): string => `${name} is on ${teamLabel(team)} now, so the page moved to that team.`
export const missingText = (team: string): string => `The player in this link is not on the ${teamLabel(team)} list for these games. Choose a player above.`

export type MatchupGame = { id: string; date: string; home: string; away: string }

/**
 * Which game the page is about, and the date its numbers stop before. A selected game counts when the player's team plays in it, or
 * when it is already over (the numbers as of that day). Otherwise the team's next game. With neither there is no cutoff.
 */
export function matchupFor(selected: GameInfo | null, team: string, next: { id: string; date: string; opp: string; isHome: boolean | null } | null): { game: MatchupGame | null; isSelected: boolean; before: string } {
  if (selected && (opponentIn(selected, team) || selected.isFinal)) return { game: selected, isSelected: true, before: selected.date }
  const game = next ? { id: next.id, date: next.date, home: next.isHome ? team : next.opp, away: next.isHome ? next.opp : team } : null
  return { game, isSelected: false, before: game?.date ?? '' }
}
