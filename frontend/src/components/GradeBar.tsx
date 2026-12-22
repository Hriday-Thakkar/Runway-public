import { gradePos } from '@/lib/format'

/** Grade progress bar, 70% -> 100% scale with a goal tick (DESIGN §3.13). */
export function GradeBar({ grade, goal, needsAttention, thick }: { grade: number; goal: number; needsAttention?: boolean; thick?: boolean }) {
  const h = thick ? 8 : 6
  return (
    <div
      role="img"
      aria-label={`Grade ${grade.toFixed(1)}%, goal ${goal}%`}
      style={{ position: 'relative', height: h, borderRadius: 100, background: 'rgba(10,19,23,.08)' }}
    >
      <div style={{ width: `${gradePos(grade).toFixed(1)}%`, height: '100%', borderRadius: 100, background: needsAttention ? 'var(--warn)' : 'var(--ink-deep)' }} />
      <span style={{ position: 'absolute', left: `${gradePos(goal).toFixed(1)}%`, top: -4, width: 2, height: thick ? 16 : 14, borderRadius: 2, background: 'var(--primary)' }} />
    </div>
  )
}
