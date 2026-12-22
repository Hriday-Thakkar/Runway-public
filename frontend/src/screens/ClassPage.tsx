import { useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { PageShell } from '@/components/PageShell'
import { GradeBar } from '@/components/GradeBar'
import { WhyList } from '@/components/WhyList'
import { SourceDocDrawer } from '@/components/SourceDocDrawer'
import { ConfidenceCard } from '@/components/ConfidenceCard'
import { GoalCard } from '@/components/GoalCard'
import { SyllabusCard } from '@/components/SyllabusCard'
import { RevisionCard } from '@/components/RevisionCard'
import { Button } from '@/components/ui/Button'
import type { ClassDetail } from '@/data/contract'
import { useClassColor } from '@/data/useClassColor'
import { useClass } from '@/data/useClass'
import { clockShort, dueLabel, parseLocal, weekdayMonthDay } from '@/lib/format'
import { usePageTitle } from '@/lib/usePageTitle'

const two = (n: number) => n.toFixed(2)

export function ClassPage() {
  const { key = '' } = useParams()
  const q = useClass(key)
  const [sourceId, setSourceId] = useState<string | null>(null)
  const d = q.data
  // An unknown class (the query answered null) shows "Class not found", not the raw slug in capitals.
  const missing = q.isSuccess && !d
  const code = d?.class.code ?? (missing ? 'Class not found' : key.toUpperCase())

  usePageTitle(code)
  return (
    <PageShell>
      <nav aria-label="Breadcrumb" style={{ display: 'flex', alignItems: 'center', gap: 8, padding: '8px 8px 0', fontSize: 14, color: 'var(--steel)' }}>
        <Link to="/classes" className="textlink">Classes</Link>
        <span aria-hidden="true">/</span>
        <span aria-current="page">{code}</span>
      </nav>
      {q.isLoading ? (
        <ClassSkeleton />
      ) : q.isError ? (
        <div className="glass" style={{ padding: 24, display: 'flex', alignItems: 'center', gap: 12, flexWrap: 'wrap' }}>
          <h1 className="sr-only">{code}</h1>
          <p role="alert" style={{ margin: 0, fontSize: 14, color: 'var(--warn-text)' }}>Couldn't load this class. Try again.</p>
          <Button sm onClick={() => void q.refetch()}>Try again</Button>
        </div>
      ) : !d ? (
        <div className="glass" style={{ padding: 28, display: 'flex', flexDirection: 'column', gap: 10, alignItems: 'flex-start' }}>
          <h1 className="h2" style={{ margin: 0 }}>We couldn't find that class</h1>
          <p className="meta" style={{ margin: 0 }}>It may have ended, or it isn't in your Canvas yet.</p>
          <Link to="/classes" className="pill p-ghost sm">See your classes</Link>
        </div>
      ) : (
        <>
          <Hero d={d} />
          <div className="stack-sm" style={{ display: 'grid', gridTemplateColumns: 'minmax(0,1.4fr) minmax(0,1fr)', gap: 20, alignItems: 'start' }}>
            {/* No rating yet (contract 3.3 "Nulls"; a class is scored on its first sync, app/pipeline/process.py):
                no Why list and no confidence slider, since both explain or adjust a number Runway does
                not have. Coming up takes the wide column. */}
            {d.confidence ? (
              <WhyList label={d.confidence.label} rows={d.why} note={d.standingNote} onSource={setSourceId} />
            ) : (
              <ComingUp d={d} />
            )}
            <div style={{ display: 'flex', flexDirection: 'column', gap: 20 }}>
              <ToStudy d={d} />
              {d.confidence && <ComingUp d={d} />}
            </div>
          </div>
          <SyllabusCard key={`syl-${d.class.key}`} detail={d} />
          <GoalCard key={`goal-${d.class.key}`} detail={d} />
          <RevisionCard key={`rev-${d.class.key}`} classKey={d.class.key} code={d.class.code} />
          {d.confidence && <ConfidenceCard key={d.class.key} detail={d} confidence={d.confidence} />}

        </>
      )}
      <SourceDocDrawer id={sourceId} onClose={() => setSourceId(null)} />
    </PageShell>
  )
}

function Hero({ d }: { d: ClassDetail }) {
  const color = useClassColor()
  const c = d.confidence
  const next = d.comingUp.find((x) => x.kind !== 'final') ?? null
  const final = d.comingUp.find((x) => x.kind === 'final') ?? null
  const need = Object.entries(d.finalNeeded)
  const instructor = d.class.instructor
  return (
    <section aria-labelledby="h-cls" className="glass stack-sm" style={{ padding: 32, display: 'grid', gridTemplateColumns: 'minmax(0,1.4fr) minmax(0,1fr)', gap: 32, alignItems: 'center' }}>
      <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
        <span style={{ display: 'inline-flex', alignItems: 'center', gap: 8, fontSize: 14, fontWeight: 700, color: 'var(--steel)' }}>
          <span className="dot" aria-hidden="true" style={{ background: color(d.class.key) }} />
          {d.class.code} · {instructor}
        </span>
        <h1 id="h-cls" className="h1">{d.class.name}</h1>
        {c ? (
          <div style={{ display: 'flex', alignItems: 'baseline', gap: 14, flexWrap: 'wrap' }}>
            <span style={{ fontSize: 22, fontWeight: 600, color: 'var(--ink-deep)' }}>{c.label}</span>
            <span className="num meta">
              confidence {two(c.value)}
              {c.previous !== null && `, ${c.previous > c.value ? 'down' : 'up'} from ${two(c.previous)}`}
              {c.reason && ` ${c.reason}`}
            </span>
          </div>
        ) : (
          <p className="meta" style={{ margin: 0 }}>Not rated yet. Runway rates a class once it has read your grades from Canvas.</p>
        )}
        {need.length >= 2 && (
          <p style={{ margin: 0, fontSize: 17, color: 'var(--ink)' }}>
            You need <strong className="num">{need[0][1]}%</strong> on the final for an {need[0][0]}, or <strong className="num">{need[1][1]}%</strong> to keep your {need[1][0]}.
          </p>
        )}
      </div>
      <div className="well" style={{ padding: 22, display: 'flex', flexDirection: 'column', gap: 12 }}>
        <div style={{ display: 'flex', alignItems: 'baseline', gap: 12 }}>
          {d.grade.letter && <span style={{ fontSize: 56, lineHeight: 1, fontWeight: 600, letterSpacing: '-1.2px', color: 'var(--ink-deep)' }}>{d.grade.letter}</span>}
          {d.grade.canvas !== null ? (
            <span className="num" style={{ fontSize: 18, color: 'var(--charcoal)' }}>{d.grade.canvas}%</span>
          ) : (
            <span style={{ fontSize: 18, color: 'var(--steel)' }}>No grade yet</span>
          )}
        </div>
        {d.grade.canvas !== null && d.goal && <GradeBar grade={d.grade.canvas} goal={d.goal.pct} thick />}
        <span className="meta">{d.goal ? `Goal ${d.goal.letter} (${d.goal.pct}%). Bar runs from 70% to 100%.` : 'No goal set'}</span>
        {next && (
          <div style={{ borderTop: '1px solid var(--divider)', paddingTop: 10, display: 'flex', justifyContent: 'space-between', gap: 12, fontSize: 14 }}>
            <span style={{ color: 'var(--charcoal)' }}>Next</span>
            <span className="num" style={{ color: 'var(--ink-deep)', fontWeight: 600, textAlign: 'right' }}>{next.title} · {dueLabel(next.dueAt)}</span>
          </div>
        )}
        {final && (
          <div style={{ display: 'flex', justifyContent: 'space-between', gap: 12, fontSize: 14 }}>
            <span style={{ color: 'var(--charcoal)' }}>Final</span>
            <span className="num" style={{ color: 'var(--ink-deep)', fontWeight: 600 }}>{dueLabel(final.dueAt)}</span>
          </div>
        )}
      </div>
    </section>
  )
}

function ToStudy({ d }: { d: ClassDetail }) {
  return (
    <section aria-labelledby="h-study" className="glass" style={{ padding: 24, display: 'flex', flexDirection: 'column', gap: 14 }}>
      <h2 id="h-study" className="h2">What to study</h2>
      {d.toStudy.length === 0 ? (
        <p className="meta" style={{ margin: 0 }}>Nothing extra to study for {d.class.code} right now.</p>
      ) : (
        d.toStudy.map((t) => (
          <div key={t.topic} className="well" style={{ padding: 16, display: 'flex', flexDirection: 'column', gap: t.keep ? 6 : 8 }}>
            <h3 style={{ margin: 0, fontSize: 16, fontWeight: 600, color: 'var(--ink-deep)' }}>{t.keep ? `Keep doing: ${t.topic}` : t.topic}</h3>
            {t.keep ? (
              <span style={{ fontSize: 14, color: 'var(--charcoal)' }}>{t.quote && `“${t.quote}” `}No extra time planned.</span>
            ) : (
              t.quote && (
                <blockquote style={{ margin: 0, fontSize: 14, color: 'var(--charcoal)' }}>
                  “{t.quote}”
                  {t.quoteSource && <span style={{ display: 'block', fontSize: 13, color: 'var(--steel)', marginTop: 4 }}>{t.quoteSource}</span>}
                </blockquote>
              )
            )}
            {t.inPlan && (
              <span style={{ fontSize: 14, color: 'var(--ink)' }}>
                In your plan:{' '}
                <Link to="/plan" style={{ fontWeight: 700, color: 'var(--ink-deep)' }}>
                  {weekdayMonthDay(parseLocal(t.inPlan.startsAt))}, {clockShort(parseLocal(t.inPlan.startsAt))} · {t.inPlan.hours} h focus block
                </Link>
              </span>
            )}
          </div>
        ))
      )}
    </section>
  )
}

function ComingUp({ d }: { d: ClassDetail }) {
  return (
    <section aria-labelledby="h-up" className="glass" style={{ padding: '24px 16px 12px', display: 'flex', flexDirection: 'column', gap: 2 }}>
      <h2 id="h-up" className="h2" style={{ padding: '0 8px 8px' }}>Coming up</h2>
      {d.comingUp.length === 0 ? (
        <p className="meta" style={{ margin: 0, padding: '0 8px 12px' }}>Nothing is due in {d.class.code} for now.</p>
      ) : (
        <ul style={{ margin: 0, padding: 0, listStyle: 'none' }}>
          {d.comingUp.map((x) => (
            <li key={x.title} className="row" style={{ padding: '10px 8px', display: 'flex', flexDirection: 'column', gap: 2 }}>
              <span style={{ display: 'flex', justifyContent: 'space-between', gap: 8 }}>
                <span style={{ fontSize: 15, fontWeight: 600, color: 'var(--ink-deep)' }}>{x.title}</span>
                <span className="num" style={{ fontSize: 14, whiteSpace: 'nowrap' }}>{dueLabel(x.dueAt)}</span>
              </span>
              <span className="meta">{x.sourceNote}</span>
            </li>
          ))}
        </ul>
      )}
    </section>
  )
}

/** Loading: the page's card shapes in grey. */
function ClassSkeleton() {
  return (
    <div role="status" aria-label="Loading this class" style={{ display: 'flex', flexDirection: 'column', gap: 20 }}>
      <div className="glass stack-sm" style={{ padding: 32, display: 'grid', gridTemplateColumns: 'minmax(0,1.4fr) minmax(0,1fr)', gap: 32 }}>
        <div style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
          <div className="skeleton" style={{ height: 16, width: '40%' }} />
          <div className="skeleton" style={{ height: 40, width: '80%' }} />
          <div className="skeleton" style={{ height: 22, width: '55%' }} />
        </div>
        <div className="skeleton" style={{ height: 200 }} />
      </div>
      <div className="stack-sm" style={{ display: 'grid', gridTemplateColumns: 'minmax(0,1.4fr) minmax(0,1fr)', gap: 20 }}>
        <div className="glass skeleton" style={{ height: 420 }} />
        <div className="glass skeleton" style={{ height: 420 }} />
      </div>
    </div>
  )
}
