import { Link } from 'react-router-dom'
import type { ClassLabel, RosterStudent } from '@/data/contract'
import { updatedLabel } from '@/lib/format'
import { BusyStrip } from './BusyStrip'
import { sharesLine } from './shares'

const LABEL_ORDER: ClassLabel[] = ['On track', 'Needs attention', 'Strong']

/** Roster card (DESIGN §6 08a). The whole card opens the summary; the link sits on the name (§3.47). */
export function StudentCard({ s, today }: { s: RosterStudent; today: string }) {
  const counts = LABEL_ORDER.filter((l) => s.labelCounts[l])
  return (
    <article className="glass card-link-host" style={{ padding: 24, display: 'flex', flexDirection: 'column', gap: 16, color: 'var(--ink)' }}>
      <div style={{ display: 'flex', justifyContent: 'space-between', gap: 10, alignItems: 'flex-start' }}>
        <span style={{ display: 'flex', flexDirection: 'column' }}>
          <h2 style={{ margin: 0, fontSize: 18, fontWeight: 600, color: 'var(--ink-deep)' }}>
            <Link to={`/supporter/students/${s.id}`} className="card-link">{s.name}</Link>
          </h2>
          <span className="sub">{s.meta}</span>
        </span>
        <span className="sub" style={{ fontSize: 13, textAlign: 'right' }}>Updated {updatedLabel(s.updatedAt, today)}</span>
      </div>
      {counts.length > 0 && (
        <ul aria-label="Classes by status" style={{ listStyle: 'none', margin: 0, padding: 0, display: 'flex', gap: 8, flexWrap: 'wrap' }}>
          {counts.map((l) => (
            <li key={l} className="badge" style={{ background: 'rgba(10,19,23,.06)', color: 'var(--ink)' }}>{s.labelCounts[l]} {l}</li>
          ))}
        </ul>
      )}
      <BusyStrip weeks={s.weeks} today={today} />
      <span style={{ fontSize: 13, color: 'var(--steel)', borderTop: '1px solid var(--divider)', paddingTop: 10 }}>{sharesLine(s.shares)}</span>
    </article>
  )
}
