import { useEffect, useState } from 'react'
import { fetchForm } from '../api.ts'
import { parseHash } from './pages.ts'
import { movedText } from './selection.ts'
import type { PlayerOption, Team } from '../types.ts'

/**
 * For a chosen player who is not on the team's list (a trade, or an old link): finds their current team and moves the page there,
 * saying so. `missing` is true when they cannot be placed, and the page then asks for a choice instead of picking someone else.
 */
export function useMovedPlayer(team: string, teams: Team[] | null, players: PlayerOption[] | null, playerId: string, move: (team: string) => void) {
  const [hadTeam] = useState(() => !!parseHash(window.location.hash).team) // a link with no team is not a "move"
  const [notice, setNotice] = useState('')
  const [lost, setLost] = useState('') // the player and team the lookup failed for
  const absent = !!playerId && !!players && !players.some((p) => p.id === playerId)

  useEffect(() => {
    if (!absent || !teams) return
    let cancelled = false
    fetchForm(playerId, 'regular-season')
      .then((f) => {
        if (cancelled) return
        const now = 'none' in f ? '' : f.player.team
        if (now && now !== team && teams.some((t) => t.team === now)) {
          if (hadTeam && !('none' in f)) setNotice(movedText(f.player.name, now))
          move(now)
        } else setLost(`${playerId}:${team}`)
      })
      .catch(() => !cancelled && setLost(`${playerId}:${team}`))
    return () => {
      cancelled = true
    }
    // `move` is a new function on every render; the lookup depends only on who is chosen and where.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [absent, playerId, team, teams])

  return { absent, missing: absent && lost === `${playerId}:${team}`, notice, clearNotice: () => setNotice('') }
}
