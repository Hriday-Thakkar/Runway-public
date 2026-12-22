import { Icon } from '@/components/icons/Icon'
import { Button } from '@/components/ui/Button'
import { addDays, isoDate, monthDay, mondayOf, parseLocal } from '@/lib/format'

/**
 * Previous / next week arrows around the week's dates, plus "This week" when another week is showing
 * (DESIGN §3.59). Used by Plan (Day by day) and Week at a glance; both take `?week=YYYY-MM-DD`.
 */
/** Arrow buttons look like the capsule's tabs (40px, no border), so this capsule matches its neighbours. */
const ARROW = { width: 40, padding: 0, justifyContent: 'center' } as const

export function WeekStepper({ weekStart, today, onChange }: { weekStart: string; today: string; onChange: (week: string) => void }) {
  const start = parseLocal(weekStart)
  const current = mondayOf(today)
  const range = `${monthDay(start)} – ${monthDay(addDays(start, 6))}`
  return (
    <span style={{ display: 'inline-flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
      <span role="group" aria-label={`Week, ${range}`} className="glass" style={{ display: 'inline-flex', alignItems: 'center', padding: 4, borderRadius: 100, gap: 2 }}>
        <button type="button" className="tab" style={ARROW} aria-label="Previous week" onClick={() => onChange(isoDate(addDays(start, -7)))}>
          <span style={{ display: 'inline-flex', transform: 'scaleX(-1)' }}>
            <Icon name="chevron-right" />
          </span>
        </button>
        <span aria-live="polite" className="num" style={{ minWidth: 112, textAlign: 'center', fontSize: 14, fontWeight: 700, color: 'var(--ink-deep)', whiteSpace: 'nowrap' }}>
          {weekStart === current ? 'This week' : range}
        </span>
        <button type="button" className="tab" style={ARROW} aria-label="Next week" onClick={() => onChange(isoDate(addDays(start, 7)))}>
          <Icon name="chevron-right" />
        </button>
      </span>
      {weekStart !== current && <Button onClick={() => onChange(current)}>This week</Button>}
    </span>
  )
}
