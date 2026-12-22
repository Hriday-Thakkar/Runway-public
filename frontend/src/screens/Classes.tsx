import { PageShell } from '@/components/PageShell'
import { ClassCard } from '@/components/ClassCard'
import { Button, LinkButton } from '@/components/ui/Button'
import { useClasses } from '@/data/useHome'
import { usePageTitle } from '@/lib/usePageTitle'

/** Classes list (no mock-up; DESIGN §3.33): page title, then Home's class cards in a grid. */
export function Classes() {
  usePageTitle('Classes')
  const q = useClasses()
  const classes = q.data?.classes
  return (
    <PageShell>
      <header style={{ display: 'flex', flexDirection: 'column', gap: 4, padding: '12px 8px 0' }}>
        <h1 className="h1">Classes</h1>
        {classes && classes.length > 0 && (
          <span style={{ fontSize: 16, color: 'var(--charcoal)' }}>Your {classes.length} {classes.length === 1 ? 'class' : 'classes'} this term. Open one to see why Runway rates it the way it does.</span>
        )}
      </header>
      {q.isError && (
        <section className="glass" style={{ padding: 24, display: 'flex', flexDirection: 'column', gap: 12, alignItems: 'flex-start' }}>
          <p role="alert" style={{ margin: 0, fontSize: 15, color: 'var(--warn-text)' }}>Couldn't load your classes. Try again.</p>
          <Button sm onClick={() => void q.refetch()}>Try again</Button>
        </section>
      )}
      {q.isPending && (
        <div role="status" aria-label="Loading classes" style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(260px, 1fr))', gap: 16 }}>
          {[0, 1, 2].map((i) => (
            <div key={i} className="glass" style={{ padding: 22, display: 'flex', flexDirection: 'column', gap: 14 }}>
              <span className="skeleton" style={{ height: 16, width: '50%' }} />
              <span className="skeleton" style={{ height: 40, width: '40%' }} />
              <span className="skeleton" style={{ height: 8 }} />
            </div>
          ))}
        </div>
      )}
      {classes && classes.length === 0 && (
        <section className="glass" style={{ padding: 24, display: 'flex', flexDirection: 'column', gap: 12, alignItems: 'flex-start' }}>
          <p style={{ margin: 0, fontSize: 16, color: 'var(--charcoal)' }}>No classes yet. Pair a browser so Runway can read your classes from Canvas.</p>
          <LinkButton to="/connect" variant="ghost">Pair a browser</LinkButton>
        </section>
      )}
      {classes && classes.length > 0 && (
        <section aria-label="Your classes" style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(260px, 1fr))', gap: 16 }}>
          {classes.map((c) => <ClassCard key={c.key} c={c} />)}
        </section>
      )}
    </PageShell>
  )
}
