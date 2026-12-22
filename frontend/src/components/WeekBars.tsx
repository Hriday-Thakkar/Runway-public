import { useNavigate } from 'react-router-dom'
import * as Tooltip from '@radix-ui/react-tooltip'
import { useClassColor } from '@/data/useClassColor'
import type { Home, PlanBlock } from '@/data/contract'
import { dayShort, hourLabel, hourOf, parseLocal } from '@/lib/format'

type Props = {
  /** Seven days, Monday first (contract `Home.hoursByDay`). */
  days: Home['hoursByDay']
  /** This week's plan blocks, for the day tooltips. */
  blocks: PlanBlock[]
}

/** This-week bars (DESIGN §4.2): 7 columns, height = hours / 6 * 140px. */
export function WeekBars({ days, blocks }: Props) {
  const navigate = useNavigate()
  const color = useClassColor()
  const rows = days.map((d) => ({ ...d, day: dayShort(parseLocal(d.date)) }))
  const label = rows.map((d) => `${d.day} ${d.hours} h`).join(', ')
  return (
    <Tooltip.Provider delayDuration={150}>
      <div role="group" aria-label={label} style={{ display: 'grid', gridTemplateColumns: 'repeat(7,minmax(0,1fr))', gap: 10, alignItems: 'end', height: 170 }}>
        {rows.map(({ day: d, hours: h, isToday, date }) => {
          const dayBlocks = blocks.filter((b) => b.startsAt.startsWith(date)).sort((a, b) => a.startsAt.localeCompare(b.startsAt))
          return (
            <Tooltip.Root key={date}>
              <Tooltip.Trigger asChild>
                <button
                  type="button"
                  onClick={() => navigate(`/plan?day=${d}`)}
                  aria-label={`${d}, ${h} hours planned. Open plan for this day`}
                  style={{ display: 'flex', flexDirection: 'column', alignItems: 'center', gap: 8, justifyContent: 'flex-end', height: '100%', background: 'none', border: 0, padding: 0, cursor: 'pointer' }}
                >
                  <span className="num" style={{ fontSize: 13, fontWeight: isToday ? 700 : 400, color: isToday ? 'var(--ink-deep)' : 'var(--steel)' }}>{h}</span>
                  <div style={{ width: '100%', maxWidth: 36, height: Math.round((Math.min(h, 6) / 6) * 140), borderRadius: 12, background: isToday ? 'var(--ink-deep)' : 'rgba(0,100,224,.22)' }} />
                </button>
              </Tooltip.Trigger>
              <Tooltip.Portal>
                <Tooltip.Content side="top" sideOffset={8} className="tooltip" style={{ width: 220 }}>
                  <strong>{isToday ? 'Today' : d}</strong>
                  {dayBlocks.map((b) => (
                    <div key={b.id} style={{ display: 'flex', gap: 6, alignItems: 'baseline', marginTop: 4 }}>
                      <span className="dot" style={{ background: color(b.classKey), width: 6, height: 6 }} />
                      <span>{b.title} · {hourLabel(hourOf(b.startsAt))}</span>
                    </div>
                  ))}
                </Tooltip.Content>
              </Tooltip.Portal>
            </Tooltip.Root>
          )
        })}
      </div>
      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(7,minmax(0,1fr))', gap: 10, textAlign: 'center', fontSize: 13, color: 'var(--steel)', marginTop: -8 }}>
        {rows.map((d) => (
          <span key={d.date} style={d.isToday ? { fontWeight: 700, color: 'var(--ink-deep)' } : undefined}>{d.isToday ? 'Today' : d.day}</span>
        ))}
      </div>
    </Tooltip.Provider>
  )
}
