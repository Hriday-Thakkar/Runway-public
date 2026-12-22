import { useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { SupporterShell } from '@/components/supporter/SupporterShell'
import { BusyStrip } from '@/components/supporter/BusyStrip'
import { HelpCard } from '@/components/supporter/HelpCard'
import { NoteForm } from '@/components/supporter/NoteForm'
import { shareSplit } from '@/components/supporter/shares'
import { Button } from '@/components/ui/Button'
import { Toast } from '@/components/ui/Toast'
import { ApiFailure } from '@/data/api'
import { CLASS_COLOR } from '@/data/demo'
import type { SupporterSummary as Summary } from '@/data/contract'
import { useSummary } from '@/data/useSupporter'
import { updatedLabel } from '@/lib/format'
import { usePageTitle } from '@/lib/usePageTitle'
import { useSession } from '@/data/useSession'

/** 08b Supporter summary (DESIGN §6 08b): only what the student shares; grades only when shared. */
export function SupporterSummary() {
  const { today } = useSession()
  const { id = '' } = useParams()
  const q = useSummary(id)
  const [toast, setToast] = useState<string | null>(null)
  usePageTitle(q.data ? `How ${q.data.student.firstName}'s term is going` : 'Summary')
  return (
    <SupporterShell maxWidth={1120}>
      <Link to="/supporter" className="pill p-link sm" style={{ alignSelf: 'flex-start', marginBottom: -16 }}>All students</Link>
      {q.isPending && (
        <div role="status" aria-label="Loading summary" className="glass" style={{ padding: 28, display: 'flex', flexDirection: 'column', gap: 14 }}>
          <span className="skeleton" style={{ height: 28, width: '60%' }} />
          <span className="skeleton" style={{ height: 16 }} />
          <span className="skeleton" style={{ height: 16, width: '80%' }} />
        </div>
      )}
      {q.isError && <LoadError notFound={q.error instanceof ApiFailure && q.error.status === 404} onRetry={() => void q.refetch()} />}
      {q.data && <Body s={q.data} today={today} onSent={setToast} />}
      <Toast message={toast} onDone={() => setToast(null)} />
    </SupporterShell>
  )
}

function Body({ s, today, onSent }: { s: Summary; today: string; onSent: (m: string) => void }) {
  const name = s.student.firstName
  const { shared, not } = shareSplit(s.shares)
  return (
    <>
      <header style={{ display: 'flex', flexWrap: 'wrap', justifyContent: 'space-between', alignItems: 'flex-end', gap: 12, padding: '12px 8px 0' }}>
        <div style={{ display: 'flex', flexDirection: 'column', gap: 4 }}>
          <span style={{ fontSize: 14, fontWeight: 700, color: 'var(--steel)' }}>Shared by {name} · updated {updatedLabel(s.updatedAt, today)}</span>
          <h1 style={{ margin: 0, fontSize: 36, lineHeight: 1.2, fontWeight: 600, letterSpacing: '-.7px', color: 'var(--ink-deep)' }}>How {name}'s term is going</h1>
        </div>
        <span className="glass" style={{ borderRadius: 100, padding: '10px 16px', fontSize: 14, color: 'var(--ink)' }}>
          {name} shares: <strong>{shared.join(', ')}</strong>.{not.length > 0 && <> Not shared: <strong>{not.join(', ')}</strong>.</>}
        </span>
      </header>
      <HelpCard brief={s.brief} firstName={name} />
      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(380px, 1fr))', gap: 16, alignItems: 'start' }}>
        <section aria-labelledby="h-st" className="glass" style={{ padding: 24, display: 'flex', flexDirection: 'column' }}>
          <h2 id="h-st" className="h2" style={{ paddingBottom: 8 }}>Classes</h2>
          <ul style={{ listStyle: 'none', margin: 0, padding: 0 }}>
            {s.classes.map((c) => (
              <li key={c.code} style={{ display: 'grid', gridTemplateColumns: 'minmax(0, 1fr) auto', gap: 12, padding: '12px 0', borderTop: '1px solid var(--divider)', fontSize: 15 }}>
                <span style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
                  <span className="dot" style={{ background: CLASS_COLOR[c.key] ?? 'var(--steel)' }} />
                  <span style={{ fontWeight: 600, color: 'var(--ink-deep)' }}>{c.code}</span>
                </span>
                <span style={{ fontWeight: 600, color: 'var(--ink)' }}>
                  {c.label}
                  {c.grade !== undefined && <span style={{ fontWeight: 400, color: 'var(--charcoal)' }}> · {c.grade.toFixed(1)}%</span>}
                </span>
              </li>
            ))}
          </ul>
        </section>
        <section aria-labelledby="h-wk" className="glass" style={{ padding: 24, display: 'flex', flexDirection: 'column', gap: 16 }}>
          <h2 id="h-wk" className="h2">Busy weeks ahead</h2>
          <BusyStrip weeks={s.weeks} today={today} />
          <NoteForm studentId={s.student.id} firstName={name} onSent={onSent} />
        </section>
      </div>
      <p style={{ margin: 0, padding: '0 8px', fontSize: 14, color: 'var(--steel)' }}>
        You can't change {name}'s plan or settings. {name} sees when you open this page.
      </p>
    </>
  )
}

function LoadError({ notFound, onRetry }: { notFound: boolean; onRetry: () => void }) {
  return (
    <section className="glass" style={{ padding: 24, display: 'flex', flexDirection: 'column', gap: 12, alignItems: 'flex-start' }}>
      {notFound ? (
        <>
          <h1 style={{ margin: 0, fontSize: 22, fontWeight: 600, color: 'var(--ink-deep)' }}>This summary isn't available</h1>
          <p style={{ margin: 0, fontSize: 15, color: 'var(--charcoal)' }}>The student may have stopped sharing with you.</p>
        </>
      ) : (
        <>
          <p role="alert" style={{ margin: 0, fontSize: 15, color: 'var(--charcoal)' }}>Couldn't load this summary. Try again.</p>
          <Button sm onClick={onRetry}>Try again</Button>
        </>
      )}
    </section>
  )
}
