import { useState } from 'react'
import { findPlayers } from '../lib/history.ts'
import { teamLabel } from '../lib/format.ts'

type Found = { id: string; name: string; team: string }

/** Type a name, pick a player: no need to know the team. Enter picks the first match, Escape clears. */
export function PlayerSearch({ players, onPick }: { players: Found[] | null; onPick: (p: Found) => void }) {
  const [query, setQuery] = useState('')
  const found = findPlayers(players ?? [], query)
  function pick(p: Found) {
    setQuery('')
    onPick(p)
  }
  return (
    <form
      role="search"
      className="flex w-full max-w-md flex-col gap-1.5"
      onSubmit={(e) => {
        e.preventDefault()
        if (found[0]) pick(found[0])
      }}
    >
      <label className="flex flex-col gap-1.5">
        <span className="text-xs font-semibold tracking-wider text-(--muted) uppercase">Find a player</span>
        <input
          type="search"
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          onKeyDown={(e) => e.key === 'Escape' && setQuery('')}
          placeholder={players ? 'Type a name' : 'Loading players...'}
          autoComplete="off"
          className="h-12 rounded-xl border border-(--pillBorder) bg-(--inputBg) px-3.5 text-base text-(--text)"
        />
      </label>
      {found.length > 0 && (
        <ul className="m-0 flex list-none flex-col gap-1 rounded-xl border border-(--border) bg-(--inputBg) p-1">
          {found.map((p) => (
            <li key={p.id}>
              <button type="button" onClick={() => pick(p)} className="flex min-h-11 w-full cursor-pointer items-center justify-between gap-3 rounded-lg px-3 text-left text-sm font-semibold hover:bg-(--pill)">
                <span>{p.name}</span>
                <span className="text-xs font-normal text-(--muted)">{teamLabel(p.team)}</span>
              </button>
            </li>
          ))}
        </ul>
      )}
      {players && query.trim().length >= 2 && found.length === 0 && <div className="text-sm text-(--muted)">No player on this season&apos;s rosters matches.</div>}
    </form>
  )
}
