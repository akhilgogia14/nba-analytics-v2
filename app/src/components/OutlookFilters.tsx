import { pillClass, pillStyle } from '../lib/styles.ts'
import { SPANS, WHERES, type GameFilter } from '../lib/outlookFilters.ts'

const label = 'text-xs font-semibold tracking-wider text-(--muted) uppercase'

/** Two rows of pills: how many games (Total, Last 3, 5, 10) and where (all, home, away). They change the games shown, not the baseline. */
export function OutlookFilters({ filter, onChange }: { filter: GameFilter; onChange: (f: GameFilter) => void }) {
  return (
    <div className="flex flex-wrap items-end gap-x-6 gap-y-3" data-filters>
      <div role="group" aria-label="How many games" className="flex flex-col gap-1.5">
        <span className={label}>Games</span>
        <div className="flex flex-wrap gap-2">
          {SPANS.map((s) => (
            <button key={String(s.key)} type="button" aria-pressed={filter.span === s.key} onClick={() => onChange({ ...filter, span: s.key })} className={pillClass} style={pillStyle(filter.span === s.key)}>
              {s.label}
            </button>
          ))}
        </div>
      </div>
      <div role="group" aria-label="Home or away" className="flex flex-col gap-1.5">
        <span className={label}>Where</span>
        <div className="flex flex-wrap gap-2">
          {WHERES.map((w) => (
            <button key={w.key} type="button" aria-pressed={filter.where === w.key} onClick={() => onChange({ ...filter, where: w.key })} className={pillClass} style={pillStyle(filter.where === w.key)}>
              {w.label}
            </button>
          ))}
        </div>
      </div>
    </div>
  )
}
