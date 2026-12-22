import { Link, useLocation } from 'react-router-dom'
import { SupporterShell } from '@/components/supporter/SupporterShell'
import { StudentCard } from '@/components/supporter/StudentCard'
import { Button } from '@/components/ui/Button'
import { useRoster } from '@/data/useSupporter'
import { numberWord } from '@/lib/format'
import { usePageTitle } from '@/lib/usePageTitle'
import { useSession } from '@/data/useSession'

/** 08a Supporter roster: one card per student who shares (DESIGN §6 08a, INTERACTIONS 08). */
export function Supporter() {
  const { today } = useSession()
  usePageTitle('Students who share with you')
  const q = useRoster()
  const n = q.data?.students.length ?? 0
  // Set by /join after a code was accepted (INTERACTIONS 08c).
  const joined = (useLocation().state as { joined?: string } | null)?.joined
  return (
    <SupporterShell>
      <header style={{ display: 'flex', flexDirection: 'column', gap: 4, padding: '12px 8px 0' }}>
        {q.data && <span style={{ fontSize: 14, fontWeight: 700, color: 'var(--steel)' }}>{q.data.supporter.name} · {q.data.supporter.role}</span>}
        <h1 style={{ margin: 0, fontSize: 36, lineHeight: 1.2, fontWeight: 600, letterSpacing: '-.7px', color: 'var(--ink-deep)' }}>Students who share with you</h1>
        {q.data && n > 0 && (
          <p style={{ margin: 0, fontSize: 16, color: 'var(--charcoal)' }}>
            {numberWord(n)} {n === 1 ? 'student' : 'students'}. You see only what each one chose to share.{' '}
            <Link to="/join" className="pill p-link">Add a student with a code</Link>
          </p>
        )}
      </header>
      {joined && (
        <p role="status" className="well" style={{ margin: 0, padding: '12px 16px', fontSize: 15, color: 'var(--charcoal)' }}>
          You can now see {joined}'s summary.
        </p>
      )}
      {q.isPending && (
        <div role="status" aria-label="Loading students" style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(320px, 1fr))', gap: 16 }}>
          {[0, 1, 2].map((i) => (
            <div key={i} className="glass" style={{ padding: 24, display: 'flex', flexDirection: 'column', gap: 14 }}>
              <span className="skeleton" style={{ height: 20, width: '55%' }} />
              <span className="skeleton" style={{ height: 14, width: '40%' }} />
              <span className="skeleton" style={{ height: 28, width: '70%' }} />
              <span className="skeleton" style={{ height: 8 }} />
            </div>
          ))}
        </div>
      )}
      {q.isError && (
        <section className="glass" style={{ padding: 24, display: 'flex', flexDirection: 'column', gap: 12, alignItems: 'flex-start' }}>
          <p role="alert" style={{ margin: 0, fontSize: 15, color: 'var(--charcoal)' }}>Couldn't load the students who share with you. Try again.</p>
          <Button sm onClick={() => void q.refetch()}>Try again</Button>
        </section>
      )}
      {q.data && n === 0 && (
        <section className="glass" style={{ padding: 24 }}>
          <p style={{ margin: 0, fontSize: 16, color: 'var(--charcoal)' }}>No students share with you yet. When a student gives you a code, enter it and they show up here.</p>
          <div style={{ marginTop: 12 }}>
            <Link to="/join" className="pill p-ink">Enter a code</Link>
          </div>
        </section>
      )}
      {q.data && n > 0 && (
        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(320px, 1fr))', gap: 16 }}>
          {q.data.students.map((s) => <StudentCard key={s.id} s={s} today={today} />)}
        </div>
      )}
      <p style={{ margin: 0, padding: '0 8px', fontSize: 14, color: 'var(--steel)' }}>
        Supporters can't change a student's plan or settings. Students see every time you open their summary.
      </p>
    </SupporterShell>
  )
}
