import type { ReactNode } from 'react'
import { NavLink } from 'react-router-dom'
import { Wordmark } from '@/components/NavCapsule'
import { Button } from '@/components/ui/Button'
import { useAction } from '@/lib/useAction'
import { useAuthActions } from '@/data/useAuth'

const TABS = [
  { to: '/admin', label: 'Runs' },
  { to: '/admin/held', label: 'Held' },
  { to: '/admin/usage', label: 'Usage' },
  { to: '/admin/evals', label: 'Evals' },
]

/**
 * Admin pages (DESIGN §6 09, §3.49): wordmark + neutral "Admin" badge, tabs, then on the right the
 * attention badge "Example numbers" while the API says the numbers are made up, and Sign out.
 */
export function AdminShell({ example, children }: { example: boolean; children: ReactNode }) {
  const { signOut } = useAuthActions()
  const out = useAction(() => signOut())
  return (
    <div className="app">
      <div className="page" style={{ maxWidth: 1280, gap: 28 }}>
        <nav aria-label="Admin" className="glass nav-capsule" style={{ flexWrap: 'wrap', gap: 6 }}>
          <Wordmark />
          <span className="badge badge--neutral" style={{ marginRight: 12 }}>Admin</span>
          {TABS.map((t) => (
            <NavLink key={t.to} to={t.to} end className="tab">{t.label}</NavLink>
          ))}
          <span style={{ flex: 1 }} />
          {example && <span className="badge badge--attention">Example numbers</span>}
          {out.error && <span role="alert" style={{ fontSize: 14, color: 'var(--warn-text)', marginLeft: 8 }}>Couldn't sign out. Try again.</span>}
          <Button sm busy={out.busy} busyLabel="Signing out…" onClick={out.fire} style={{ marginLeft: 8 }}>Sign out</Button>
        </nav>
        <main style={{ display: 'contents' }}>{children}</main>
      </div>
    </div>
  )
}
