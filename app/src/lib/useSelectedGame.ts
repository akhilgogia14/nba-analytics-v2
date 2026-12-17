import { useEffect, useState } from 'react'
import { fetchGame } from '../api.ts'
import { gameFromHash } from './pages.ts'
import type { GameInfo } from './selection.ts'

/** The game in the address when the page opened, looked up once. `clear` lets it go and `choose` picks another (the page then rewrites the address). */
export function useSelectedGame() {
  const [gameId, setGameId] = useState(() => gameFromHash(window.location.hash))
  const [game, setGame] = useState<GameInfo | null>(null)
  const [unavailable, setUnavailable] = useState(false)
  useEffect(() => {
    if (!gameId) return
    let cancelled = false
    fetchGame(gameId)
      .then((g) => !cancelled && setGame(g))
      .catch(() => !cancelled && setUnavailable(true))
    return () => {
      cancelled = true
    }
  }, [gameId])
  function clear() {
    setGameId('')
    setGame(null)
    setUnavailable(false)
  }
  function choose(id: string) {
    setGame(null)
    setUnavailable(false)
    setGameId(id)
  }
  return { gameId, game, unavailable, clear, choose }
}
