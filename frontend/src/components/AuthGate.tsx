import { Navigate, Outlet, useLocation } from 'react-router-dom'
import { Button } from '@/components/ui/Button'
import { useMe } from '@/data/useAuth'

type Role = 'student' | 'supporter' | 'admin'

/** Where each role starts. */
const HOME: Record<Role, string> = { student: '/', supporter: '/supporter', admin: '/admin' }

/**
 * Signed-in routes: wait for `me`, send a signed-out visitor to /login (and back afterwards).
 * `roles`: who may open these pages; anyone else goes to their own start page (the server checks too).
 */
export function RequireAuth({ roles }: { roles?: Role[] }) {
  const me = useMe()
  const location = useLocation()
  if (me.isPending) return <div className="app" aria-busy="true" />
  if (me.isError) return <Unreachable onRetry={() => void me.refetch()} />
  if (!me.data) return <Navigate to="/login" replace state={{ from: location.pathname + location.search }} />
  if (roles && !roles.includes(me.data.user.role)) return <Navigate to={HOME[me.data.user.role]} replace />
  return <Outlet />
}

/** /login and /register: a signed-in visitor goes straight to the app. */
export function PublicOnly() {
  const me = useMe()
  const location = useLocation()
  if (me.isPending) return <div className="app" aria-busy="true" />
  if (me.data) return <Navigate to={(location.state as { from?: string } | null)?.from ?? '/'} replace />
  return <Outlet />
}

function Unreachable({ onRetry }: { onRetry: () => void }) {
  return (
    <div className="app">
      <main style={{ minHeight: '100vh', display: 'flex', alignItems: 'center', justifyContent: 'center', padding: 16 }}>
        <section aria-labelledby="h-down" className="glass" style={{ width: 'min(440px, 100%)', boxSizing: 'border-box', padding: 28, display: 'flex', flexDirection: 'column', gap: 12 }}>
          <h1 id="h-down" style={{ margin: 0, fontSize: 22, fontWeight: 600, color: 'var(--ink-deep)' }}>Couldn't reach Runway</h1>
          <p role="alert" style={{ margin: 0, fontSize: 15, color: 'var(--charcoal)' }}>Check your connection and try again. Nothing in your plan changed.</p>
          <div>
            <Button sm onClick={onRetry}>Try again</Button>
          </div>
        </section>
      </main>
    </div>
  )
}
