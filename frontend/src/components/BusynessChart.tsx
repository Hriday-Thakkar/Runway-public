import { useState } from 'react'
import { Icon } from '@/components/icons/Icon'
import { Badge } from '@/components/ui/Badge'
import type { Band, PlanTerm } from '@/data/contract'
import { clock, parseLocal, weekdayMonthDay } from '@/lib/format'
import { defaultWeek } from '@/lib/plan'

const BAND_COLOR: Record<Band, string> = {
  Light: 'var(--busy-light)',
  Normal: 'var(--busy-normal)',
  Heavy: 'var(--busy-heavy)',
  Crunch: 'var(--busy-crunch)',
}
const BAND_TONE = { Light: 'neutral', Normal: 'neutral', Heavy: 'neutral', Crunch: 'warn' } as const

/** Busyness over the term (DESIGN §4.1): bar height = score × 1.5px, band word above, breakdown below. */
export function BusynessChart({ term }: { term: PlanTerm }) {
  const [selected, setSelected] = useState(() => defaultWeek(term))
  const sel = term.weeks.find((w) => w.weekStart === selected)
  const label = `Busyness by week: ${term.weeks.map((w) => `${w.label} ${w.band} ${w.score}`).join(', ')}`
  return (
    <section aria-labelledby="h-term" className="glass" style={{ flex: 1, minWidth: 0, padding: 24, display: 'flex', flexDirection: 'column', gap: 20 }}>
      <div style={{ display: 'flex', alignItems: 'baseline', gap: 12 }}>
        <h2 id="h-term" className="h2">Busyness this term</h2>
        <span className="meta">Pick a week to see what's in it</span>
      </div>
      <div role="group" aria-label={label} style={{ display: 'grid', gridTemplateColumns: `repeat(${term.weeks.length}, minmax(0,1fr))`, gap: 16, alignItems: 'end', height: 200 }}>
        {term.weeks.map((w) => {
          const isSel = w.weekStart === selected
          return (
            <button
              key={w.weekStart}
              type="button"
              aria-pressed={isSel}
              aria-label={`${w.label}: ${w.band} week, score ${w.score}`}
              onMouseEnter={() => setSelected(w.weekStart)}
              onClick={() => setSelected(w.weekStart)}
              className="blk"
              style={{ display: 'flex', flexDirection: 'column', alignItems: 'center', justifyContent: 'flex-end', gap: 8, height: '100%', background: 'none', border: 0, padding: 0, cursor: 'pointer', font: 'inherit', borderRadius: 14 }}
            >
              <span style={{ fontSize: 13, fontWeight: 700, color: w.band === 'Crunch' ? 'var(--warn-text)' : w.past ? 'var(--stone)' : 'var(--charcoal)' }}>{w.band}</span>
              <span
                aria-hidden="true"
                style={{
                  width: '100%', maxWidth: 72, height: Math.min(150, Math.round(w.score * 1.5)), borderRadius: 14, background: BAND_COLOR[w.band],
                  opacity: w.past ? 0.55 : 1, boxShadow: isSel ? '0 0 0 3px #fff, 0 0 0 5px #0a1317' : 'none',
                }}
              />
            </button>
          )
        })}
      </div>
      <div style={{ display: 'grid', gridTemplateColumns: `repeat(${term.weeks.length}, minmax(0,1fr))`, gap: 16, textAlign: 'center', fontSize: 13, marginTop: -8 }} aria-hidden="true">
        {term.weeks.map((w) => (
          <span key={w.weekStart} className="num" style={{ color: w.weekStart === term.currentWeekStart ? 'var(--ink-deep)' : 'var(--steel)', fontWeight: w.weekStart === term.currentWeekStart ? 700 : 400 }}>
            {w.label} · {w.score}
          </span>
        ))}
      </div>
      {sel && (
        <div className="well" role="status" style={{ padding: '16px 18px', display: 'flex', flexDirection: 'column', gap: 10 }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: 10, flexWrap: 'wrap' }}>
            <span style={{ fontSize: 16, fontWeight: 600, color: 'var(--ink-deep)' }}>Week of {weekdayMonthDay(parseLocal(sel.weekStart))}</span>
            <Badge tone={BAND_TONE[sel.band]} dot={BAND_COLOR[sel.band]}>{sel.band} · {sel.score}</Badge>
          </div>
          <p style={{ margin: 0, fontSize: 15, color: 'var(--charcoal)' }}>
            {sel.summary ? `${sel.band} week: ${sel.summary}.` : sel.items.length ? `${sel.band} week with ${sel.items.length} things on it.` : `${sel.band} week. Nothing is due.`}
          </p>
          {sel.items.length > 0 && (
            <ul style={{ margin: 0, padding: 0, listStyle: 'none', display: 'flex', flexDirection: 'column', gap: 4, fontSize: 14, color: 'var(--ink)' }}>
              {sel.items.map((it) => (
                <li key={`${it.title}-${it.dueAt}`} style={{ display: 'flex', gap: 8 }}>
                  <span style={{ color: 'var(--steel)', minWidth: 96 }}>{it.kind === 'exam' ? 'Exam' : it.kind === 'event' ? 'Calendar' : 'Assignment'}</span>
                  <span>
                    {it.title} · {weekdayMonthDay(parseLocal(it.dueAt))}
                    {it.dueAt.includes('T') ? `, ${clock(parseLocal(it.dueAt))}` : ''}
                  </span>
                </li>
              ))}
            </ul>
          )}
          <span style={{ display: 'inline-flex', alignItems: 'center', gap: 6, fontSize: 12, color: 'var(--steel)' }}>
            <span style={{ color: 'var(--success)', display: 'inline-flex' }}>
              <Icon name="check" size={12} />
            </span>
            Numbers checked against Canvas and your calendar
          </span>
        </div>
      )}
    </section>
  )
}
