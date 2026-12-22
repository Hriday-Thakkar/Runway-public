import type { ReactNode } from 'react'
import { Logo } from '@/components/icons/Icon'

/** Signed-out pages (DESIGN §3.31): backdrop, wordmark, one centred 440px glass card. No nav. */
export function AuthCard({ title, subtitle, children, footer }: { title: string; subtitle: string; children: ReactNode; footer: ReactNode }) {
  return (
    <div className="app">
      <main style={{ minHeight: '100vh', display: 'flex', flexDirection: 'column', alignItems: 'center', justifyContent: 'center', gap: 24, padding: '48px 16px', boxSizing: 'border-box' }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: 10, fontSize: 20, fontWeight: 700, color: 'var(--ink-deep)' }}>
          <Logo />
          Runway
        </div>
        <section aria-labelledby="h-auth" className="glass" style={{ width: 'min(440px, 100%)', boxSizing: 'border-box', padding: 28, display: 'flex', flexDirection: 'column', gap: 20 }}>
          <div style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
            <h1 id="h-auth" style={{ margin: 0, fontSize: 26, lineHeight: 1.25, fontWeight: 600, letterSpacing: '-.5px', color: 'var(--ink-deep)' }}>{title}</h1>
            <p style={{ margin: 0, fontSize: 15, color: 'var(--charcoal)' }}>{subtitle}</p>
          </div>
          {children}
        </section>
        <div style={{ fontSize: 15, color: 'var(--charcoal)', display: 'flex', alignItems: 'center', gap: 2, flexWrap: 'wrap', justifyContent: 'center' }}>{footer}</div>
      </main>
    </div>
  )
}
