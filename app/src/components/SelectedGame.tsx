import { gameNotes, gameTitle, type GameInfo } from '../lib/selection.ts'

/** The selected game, carried from page to page, with plain notes when it does not fit what is on screen. */
export function SelectedGame({ game, unavailable, team, opp, extra, switchTo, onClear }: { game: GameInfo | null; unavailable: boolean; team: string; opp: string; extra?: string; switchTo?: { label: string; onClick: () => void }; onClear: () => void }) {
  if (!game && !unavailable) return null
  const notes = [...(game && team ? gameNotes(game, team, opp) : []), ...(extra ? [extra] : [])]
  return (
    <div className="flex flex-wrap items-center gap-x-3 gap-y-2 rounded-xl border border-(--border) bg-(--panel) px-4 py-3 text-sm">
      {game ? (
        <span>
          <span className="text-(--muted)">Selected game</span> <strong>{gameTitle(game)}</strong>
        </span>
      ) : (
        <span>The game in this link is not on this season&apos;s schedule.</span>
      )}
      {switchTo && (
        <button type="button" onClick={switchTo.onClick} className="min-h-11 cursor-pointer rounded-full border border-(--pillBorder) bg-(--pill) px-4 text-xs font-semibold text-(--pillText)">
          {switchTo.label}
        </button>
      )}
      <button type="button" onClick={onClear} className="min-h-11 cursor-pointer rounded-full border border-(--pillBorder) bg-(--pill) px-4 text-xs font-semibold text-(--pillText)">
        Clear game
      </button>
      {notes.map((n) => (
        <span key={n} className="basis-full text-(--muted)">
          {n}
        </span>
      ))}
    </div>
  )
}
