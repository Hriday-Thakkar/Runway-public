import { PageShell } from '@/components/PageShell'
import { LinkButton } from '@/components/ui/Button'
import { usePageTitle } from '@/lib/usePageTitle'

/** Any signed-in URL no route matches (DESIGN §3.53): the class page's not-found card, with a way Home. */
export function NotFound() {
  usePageTitle('Page not found')
  return (
    <PageShell>
      <div className="glass" style={{ padding: 28, display: 'flex', flexDirection: 'column', gap: 10, alignItems: 'flex-start' }}>
        <h1 className="h2" style={{ margin: 0 }}>We couldn't find that page</h1>
        <p className="meta" style={{ margin: 0 }}>The link may be old or mistyped. Nothing in your plan changed.</p>
        <LinkButton to="/" variant="ink">Go to Home</LinkButton>
      </div>
    </PageShell>
  )
}
