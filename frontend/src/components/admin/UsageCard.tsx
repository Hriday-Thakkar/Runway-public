import type { UsageResponse } from '@/data/contract'
import { dayShort, monthDay, parseLocal } from '@/lib/format'

/** Model usage by day (DESIGN §3.50): one bar per day, tallest = most tokens; words under each bar. */
export function UsageCard({ u }: { u: UsageResponse }) {
  const max = Math.max(...u.days.map((d) => d.tokensM), 1)
  const total = u.days.reduce((a, d) => a + d.cost, 0)
  return (
    <section aria-labelledby="h-use" className="glass" style={{ padding: 24, display: 'flex', flexDirection: 'column', gap: 16 }}>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'baseline', gap: 12 }}>
        <h2 id="h-use" className="h2">Tokens by day</h2>
        <span className="meta" style={{ fontSize: 13 }}>About ${total} in the last {u.days.length} days</span>
      </div>
      <ul aria-label="Tokens by day" style={{ listStyle: 'none', margin: 0, padding: 0, display: 'grid', gridTemplateColumns: `repeat(${u.days.length}, minmax(0,1fr))`, gap: 12, alignItems: 'end', height: 220 }}>
        {u.days.map((d) => {
          const date = parseLocal(d.day)
          return (
            <li key={d.day} style={{ display: 'flex', flexDirection: 'column', gap: 6, alignItems: 'stretch', height: '100%', justifyContent: 'flex-end' }}>
              <span className="num" style={{ fontSize: 13, fontWeight: 600, color: 'var(--ink-deep)', textAlign: 'center' }}>{d.tokensM}M</span>
              <span aria-hidden="true" style={{ height: `${(d.tokensM / max) * 140}px`, borderRadius: 8, background: 'var(--busy-heavy)' }} />
              <span style={{ fontSize: 12, color: 'var(--steel)', textAlign: 'center' }}>{dayShort(date)} {monthDay(date)} · ${d.cost}</span>
            </li>
          )
        })}
      </ul>
    </section>
  )
}
