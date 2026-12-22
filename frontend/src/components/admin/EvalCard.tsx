import type { EvalsResponse } from '@/data/contract'
import { monthDay, parseLocal } from '@/lib/format'
import { pct } from './pct'

/** Latest evaluation (DESIGN §6 09): name, score (700, right), n (`steel`). Real numbers from eval/results.json. */
export function EvalCard({ e, title = 'Latest evaluation' }: { e: EvalsResponse; title?: string }) {
  return (
    <section aria-labelledby="h-ev" className="glass" style={{ padding: '22px 24px 16px', display: 'flex', flexDirection: 'column' }}>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'baseline', gap: 12, paddingBottom: 6 }}>
        <h2 id="h-ev" className="h2">{title}</h2>
        <span className="meta" style={{ fontSize: 13 }}>{monthDay(parseLocal(e.runAt))} · {e.passed} of {e.total} passed</span>
      </div>
      <ul aria-label="Results by kind of case" style={{ listStyle: 'none', margin: 0, padding: 0 }}>
        {e.groups.map((g) => (
          <li key={g.name} style={{ display: 'grid', gridTemplateColumns: 'minmax(0,1fr) 80px 80px', gap: 12, alignItems: 'center', padding: '12px 0', borderTop: '1px solid var(--divider)', fontSize: 16 }}>
            <span>{g.name}</span>
            <span className="num" style={{ textAlign: 'right', fontWeight: 700, color: 'var(--ink-deep)' }}>{pct(g.passed, g.n)}</span>
            <span className="num" style={{ textAlign: 'right', color: 'var(--steel)' }}>n = {g.n}</span>
          </li>
        ))}
      </ul>
      <span style={{ fontSize: 12, color: 'var(--steel)', paddingTop: 8 }}>Real run on {e.model}, scored by the eval harness. Not example numbers.</span>
    </section>
  )
}
