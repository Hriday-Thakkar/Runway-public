import type { BusyWeek } from '@/data/contract'
import { weekName } from '@/lib/format'

const FILL = { Light: 'var(--busy-light)', Normal: 'var(--busy-normal)', Heavy: 'var(--busy-heavy)', Crunch: 'var(--busy-crunch)' } as const

/** The 3-week busy strip (DESIGN §6 08a/08b): an 8px bar per week, the label under it; Crunch is red. */
export function BusyStrip({ weeks, today }: { weeks: BusyWeek[]; today: string }) {
  return (
    <ul aria-label="Busy weeks" style={{ listStyle: 'none', margin: 0, padding: 0, display: 'grid', gridTemplateColumns: `repeat(${weeks.length}, minmax(0, 1fr))`, gap: 6 }}>
      {weeks.map((w) => {
        const crunch = w.load === 'Crunch'
        return (
          <li key={w.start} style={{ display: 'flex', flexDirection: 'column', gap: 4 }}>
            <span aria-hidden="true" style={{ height: 8, borderRadius: 100, background: FILL[w.load] }} />
            <span style={{ fontSize: 12, color: crunch ? 'var(--warn-text)' : 'var(--steel)', fontWeight: crunch ? 700 : 500 }}>
              {weekName(w.start, today)} · {w.load}
            </span>
          </li>
        )
      })}
    </ul>
  )
}
