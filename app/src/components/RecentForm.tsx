import { useState } from 'react'
import { MIN_GAMES, MINUTES_GAP, PTS_GAP, STAT_NAMES, WINDOWS, headline, oneDecimal, signed, summarize, type History } from '../lib/history.ts'
import { shortDate } from '../lib/format.ts'
import { panelStyle, pillClass, pillStyle } from '../lib/styles.ts'
import { ScrollX } from './ScrollX.tsx'

const head = 'px-1.5 py-2 md:px-2 text-right text-xs font-semibold text-(--muted) uppercase'
const cell = 'px-1.5 py-2 md:px-2 md:py-2.5 text-right tabular-nums whitespace-nowrap'

/** Question one: how has this player been doing? One sentence, a small table, and on request the games behind it. */
export function RecentForm({ history, window: size, onWindow }: { history: History; window: number; onWindow: (n: number) => void }) {
  const [open, setOpen] = useState(false)
  const s = summarize(history, size)
  const sentences = headline(s)
  const games = history.games.slice(0, size)
  return (
    <section aria-labelledby="recent-form" className="flex flex-col gap-4 rounded-[18px] border border-(--border) bg-(--panel) p-5" style={panelStyle}>
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h2 id="recent-form" className="m-0 text-[20px] font-semibold tracking-tight" style={{ fontFamily: 'var(--display)' }}>
          How has this player been doing?
        </h2>
        <div className="flex gap-2" role="group" aria-label="Games to look at">
          {WINDOWS.map((w) => (
            <button key={w} type="button" aria-pressed={w === size} className={pillClass} style={pillStyle(w === size)} onClick={() => onWindow(w)}>
              Last {w}
            </button>
          ))}
        </div>
      </div>
      <div aria-live="polite" className="flex flex-col gap-1">
        <p className="m-0 text-[18px] leading-snug font-semibold">{sentences[0]}</p>
        {sentences.slice(1).map((t) => (
          <p key={t} className="m-0 text-[15px] leading-snug text-(--muted)">
            {t}
          </p>
        ))}
      </div>
      {s.games > 0 && (
        <>
          <ScrollX>
          <table className="w-full max-w-2xl border-collapse text-[14px]">
            <thead>
              <tr>
                <th className={`${head} text-left!`}>Per game</th>
                <th className={head}>Last {s.games}</th>
                <th className={head}>Season</th>
                <th className={head}>Change</th>
              </tr>
            </thead>
            <tbody>
              {s.lines.map((l) => (
                <tr key={l.stat} className="border-t border-(--border)">
                  <th scope="row" className="px-2 py-2.5 text-left font-semibold">
                    {STAT_NAMES[l.stat]}
                  </th>
                  <td className={`${cell} font-semibold`}>{oneDecimal(l.recent)}</td>
                  <td className={cell}>{oneDecimal(l.season)}</td>
                  <td className={cell}>{signed(l.diff)}</td>
                </tr>
              ))}
            </tbody>
          </table>
          </ScrollX>
          <div className="text-[13px] text-(--muted)">
            {s.games < size ? `Only ${s.games} on record. ` : ''}
            Games from {shortDate(s.firstDate!)} to {shortDate(s.lastDate!)}
            {s.borrowed > 0 ? `, ${s.borrowed} of them from an earlier season` : ''}. Season: {s.seasonGames} {s.seasonGames === 1 ? 'game' : 'games'}.
          </div>
          <div>
            <button type="button" aria-expanded={open} className={pillClass} style={pillStyle(false)} onClick={() => setOpen(!open)}>
              {open ? 'Hide the games' : 'Show the games and the calculation'}
            </button>
          </div>
          {open && (
            <div className="flex flex-col gap-3">
              <p className="m-0 max-w-2xl text-[13px] text-(--muted)">
                Each average is the plain average of the regular-season games played, newest first, before the date shown above; a missed game is left out, a game with no points counts.
                The season average includes this season&apos;s games in the window. “Above” or “below” is said only with at least {MIN_GAMES} games in the window and {MIN_GAMES} more in the
                season outside it, and a gap of at least {PTS_GAP} point or {MINUTES_GAP} minutes. These cut-offs are a starting choice, not a statistical test.
              </p>
              <ScrollX>
                <table className="w-full min-w-[360px] max-w-2xl border-collapse text-[13px]">
                  <thead>
                    <tr>
                      <th className={`${head} text-left!`}>Game</th>
                      <th className={head}>Min</th>
                      <th className={head}>Pts</th>
                      <th className={head}>3PM</th>
                      <th className={head}>Reb</th>
                      <th className={head}>Ast</th>
                    </tr>
                  </thead>
                  <tbody>
                    {games.map((g) => (
                      <tr key={g.id} className="border-t border-(--border)">
                        <th scope="row" className="px-2 py-2 text-left font-normal whitespace-nowrap">
                          {shortDate(g.date)} {g.isHome ? 'vs' : '@'} {g.opp}
                          {g.seasonLabel !== history.seasonLabel && <span className="text-(--muted)"> ({g.seasonLabel})</span>}
                        </th>
                        <td className={cell}>{g.stats.minutes === null ? '-' : Math.round(g.stats.minutes)}</td>
                        <td className={cell}>{g.stats.pts ?? '-'}</td>
                        <td className={cell}>{g.stats.fg3m ?? '-'}</td>
                        <td className={cell}>{g.stats.reb ?? '-'}</td>
                        <td className={cell}>{g.stats.ast ?? '-'}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </ScrollX>
            </div>
          )}
        </>
      )}
    </section>
  )
}
