import { Button } from '@/components/ui/Button'
import { useAuthActions, useMe } from '@/data/useAuth'
import { useAction } from '@/lib/useAction'

const ROLE = { student: 'Student', supporter: 'Supporter', admin: 'Admin' } as const

/** Account card (DESIGN §3.32): who is signed in and "Sign out". */
export function AccountCard() {
  const { data: me } = useMe()
  const { signOut } = useAuthActions()
  // On success the sign-in guard moves every page to /login, which says "You're signed out."
  const out = useAction(signOut)
  if (!me) return null
  return (
    <section aria-labelledby="h-account" className="glass" style={{ padding: 28, display: 'flex', flexWrap: 'wrap', alignItems: 'center', gap: 16 }}>
      <span aria-hidden="true" style={{ width: 52, height: 52, borderRadius: '50%', background: 'var(--hairline-soft)', display: 'inline-flex', alignItems: 'center', justifyContent: 'center', fontSize: 16, fontWeight: 700, color: 'var(--ink-deep)' }}>
        {me.user.initials}
      </span>
      <div style={{ flex: '1 1 240px', display: 'flex', flexDirection: 'column', gap: 2 }}>
        <h2 id="h-account" className="h2" style={{ margin: 0 }}>Account</h2>
        <span style={{ fontSize: 15, color: 'var(--charcoal)' }}>
          Signed in as {me.user.name} · {ROLE[me.user.role]}
        </span>
        {out.error && <span role="alert" style={{ fontSize: 14, color: 'var(--warn-text)' }}>Couldn't sign out. Try again.</span>}
      </div>
      <Button busy={out.busy} busyLabel="Signing out…" onClick={out.fire}>Sign out</Button>
    </section>
  )
}
