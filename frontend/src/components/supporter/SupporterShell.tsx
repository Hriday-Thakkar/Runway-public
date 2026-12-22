import type { ReactNode } from 'react'
import { Wordmark } from '@/components/NavCapsule'
import { Button } from '@/components/ui/Button'
import { useAction } from '@/lib/useAction'
import { useAuthActions, useMe } from '@/data/useAuth'

/**
 * Supporter pages (DESIGN §6 08, §3.46): the nav capsule holds the wordmark, a neutral "Supporter view"
 * badge, Sign out and the initials. No tabs: a supporter has the roster and one summary per student.
 */
export function SupporterShell({ children, maxWidth = 1280 }: { children: ReactNode; maxWidth?: number }) {
  const me = useMe().data
  const { signOut } = useAuthActions()
  const out = useAction(() => signOut())
  return (
    <div className="app">
      <div className="page" style={{ maxWidth, gap: 28 }}>
        <nav aria-label="Supporter" className="glass nav-capsule">
          <Wordmark />
          <span className="badge badge--neutral">Supporter view</span>
          <span style={{ flex: 1 }} />
          {out.error && <span role="alert" style={{ fontSize: 14, color: 'var(--warn-text)', marginRight: 8 }}>Couldn't sign out. Try again.</span>}
          <Button sm busy={out.busy} busyLabel="Signing out…" onClick={out.fire}>Sign out</Button>
          {me && (
            <span
              role="img"
              aria-label={me.user.name}
              style={{ width: 44, height: 44, borderRadius: '50%', display: 'inline-flex', alignItems: 'center', justifyContent: 'center', fontSize: 14, fontWeight: 700, background: 'var(--hairline-soft)', color: 'var(--ink-deep)', marginLeft: 8 }}
            >
              {me.user.initials}
            </span>
          )}
        </nav>
        <main style={{ display: 'contents' }}>{children}</main>
      </div>
    </div>
  )
}
