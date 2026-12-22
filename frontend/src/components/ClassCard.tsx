import { Link } from 'react-router-dom'
import { GradeBar } from '@/components/GradeBar'
import { StatusBadge } from '@/components/ui/Badge'
import { monthDay, parseLocal } from '@/lib/format'
import { standingLine } from '@/lib/standing'
import type { ClassSummary } from '@/data/contract'

/** `c.color` is a token name ("class-stat"). Grade, goal, label and next are null until Runway knows them. */
export function ClassCard({ c }: { c: ClassSummary }) {
  const short = c.goal && c.grade !== null ? +(c.goal.pct - c.grade).toFixed(1) : 0
  const needs = c.label === 'Needs attention'
  return (
    <Link to={`/classes/${c.key.toLowerCase()}`} className="glass" style={{ padding: 22, display: 'flex', flexDirection: 'column', gap: 16, color: 'var(--ink)' }}>
      <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 8 }}>
        <span style={{ display: 'flex', flexDirection: 'column', lineHeight: 1.3 }}>
          <span style={{ fontSize: 15, fontWeight: 700, color: 'var(--ink-deep)' }}>{c.code}</span>
          <span style={{ fontSize: 13, color: 'var(--steel)' }}>{c.short}</span>
        </span>
        <span className="dot" style={{ background: `var(--${c.color})`, width: 10, height: 10 }} />
      </div>
      <div style={{ display: 'flex', alignItems: 'baseline', gap: 10 }}>
        {c.letter && <span style={{ fontSize: 48, lineHeight: 1, fontWeight: 600, letterSpacing: '-1px', color: 'var(--ink-deep)' }}>{c.letter}</span>}
        {c.grade !== null ? (
          <span className="num" style={{ fontSize: 16, color: 'var(--charcoal)' }}>{c.grade.toFixed(1)}%</span>
        ) : (
          <span style={{ fontSize: 16, color: 'var(--steel)' }}>No grade yet</span>
        )}
      </div>
      <div style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
        {c.grade !== null && c.goal && <GradeBar grade={c.grade} goal={c.goal.pct} needsAttention={needs} />}
        <span style={{ fontSize: 13, color: 'var(--steel)' }}>
          {c.goal ? <>Goal {c.goal.letter} · {c.goal.pct}%{needs && short > 0 ? ` · ${short} points short` : ''}</> : 'No goal set'}
        </span>
        {c.standing && (
          <span style={{ fontSize: 13, color: 'var(--steel)' }}>
            {standingLine(c.standing)}{c.scale?.source === 'syllabus' ? ' · your syllabus scale' : ''}
          </span>
        )}
      </div>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 8 }}>
        {c.label ? <StatusBadge status={c.label} /> : <span />}
        <span style={{ fontSize: 13, color: 'var(--steel)' }}>
          {c.next ? `${c.next.item} · ${monthDay(parseLocal(c.next.dueAt))}` : 'Nothing due'}
        </span>
      </div>
    </Link>
  )
}
