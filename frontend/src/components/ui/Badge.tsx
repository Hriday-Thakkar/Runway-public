import type { ReactNode } from 'react'

export type Tone = 'info' | 'neutral' | 'attention' | 'warn' | 'success'

/** Status vocabulary from DESIGN §3.9 / §8 mapped to tones. */
export const STATUS_TONE: Record<string, Tone> = {
  Studying: 'info',
  'On track': 'info',
  'Not started': 'neutral',
  'Date changed': 'attention',
  'Needs your answer': 'attention',
  'Needs attention': 'warn',
  Crunch: 'warn',
  'Held for review': 'warn',
  Strong: 'success',
  'Plan updated': 'success',
  Done: 'success',
}

export function Badge({ tone, dot, children, className = '' }: { tone: Tone; dot?: string; children: ReactNode; className?: string }) {
  return (
    <span className={`badge badge--${tone} ${className}`}>
      {dot && <span className="dot" style={{ background: dot }} />}
      {children}
    </span>
  )
}

export function StatusBadge({ status }: { status: string }) {
  const tone = STATUS_TONE[status] ?? 'neutral'
  return (
    <Badge tone={tone} dot={status === 'Date changed' || status === 'Needs your answer' ? 'var(--attention)' : undefined}>
      {status}
    </Badge>
  )
}
