import type { ReactNode } from 'react'

export function QuoteBlock({ children, source }: { children: ReactNode; source: string }) {
  return (
    <blockquote className="quote" style={{ padding: '16px 18px' }}>
      “{children}”<cite>{source}</cite>
    </blockquote>
  )
}
