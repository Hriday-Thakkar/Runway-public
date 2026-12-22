import { useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import { PageShell } from '@/components/PageShell'
import { PlanViewSwitch } from '@/components/PlanViewSwitch'
import { GlanceGrid } from '@/components/GlanceGrid'
import { ConfidenceChips } from '@/components/ConfidenceChips'
import { Button } from '@/components/ui/Button'
import { WeekStepper } from '@/components/WeekStepper'
import type { ClassKey, ClassLabel, Glance as GlanceData } from '@/data/contract'
import { useGlance } from '@/data/useGlance'
import { addDays, mondayOf, monthDay, parseLocal } from '@/lib/format'
import { usePageTitle } from '@/lib/usePageTitle'
import { useSession } from '@/data/useSession'

/** 04b Week at a glance: prep windows, due dates and overlap for one week, with a what-if preview. */
export function Glance() {
  const { today } = useSession()
  usePageTitle('Week at a glance')
  const [params, setParams] = useSearchParams()
  const week = params.get('week') ?? undefined
  const [overrides, setOverrides] = useState<Record<ClassKey, ClassLabel>>({})
  const { data: glance, real, isLoading, isError, previewFailed, refetch } = useGlance(week, overrides)

  const setLevel = (key: ClassKey, label: ClassLabel) => {
    const realLabel = real?.confidenceChips.find((c) => c.classKey === key)?.label
    setOverrides((o) => {
      const next = { ...o }
      if (label === realLabel) delete next[key]
      else next[key] = label
      return next
    })
  }

  return (
    <PageShell>
      <header style={{ display: 'flex', flexWrap: 'wrap', alignItems: 'flex-end', justifyContent: 'space-between', gap: 16, padding: '12px 8px 0' }}>
        {glance ? <Heading glance={glance} today={today} picked={week !== undefined} /> : <HeadingSkeleton />}
        <div style={{ display: 'flex', gap: 10, flexWrap: 'wrap', alignItems: 'center' }}>
          <PlanViewSwitch current="glance" />
          {glance && <WeekStepper weekStart={glance.weekStart} today={today} onChange={(w) => setParams({ week: w }, { replace: true })} />}
        </div>
      </header>

      {isLoading ? (
        <GlanceSkeleton />
      ) : isError || !glance || !real ? (
        <div className="glass" style={{ padding: 24, display: 'flex', alignItems: 'center', gap: 12, flexWrap: 'wrap' }}>
          <p role="alert" style={{ margin: 0, fontSize: 14, color: 'var(--warn-text)' }}>Couldn't load the week at a glance. Try again.</p>
          <Button sm onClick={() => void refetch()}>Try again</Button>
        </div>
      ) : glance.lanes.length === 0 ? (
        <div className="glass" style={{ padding: '40px 28px', textAlign: 'center' }}>
          <p className="meta" style={{ margin: 0 }}>
            {glance.weekStart < mondayOf(today)
              ? 'This week is over. At a glance shows prep for work still ahead; use the arrows to move forward.'
              : 'Nothing to prepare this week. Prep windows show up here as deadlines come near.'}
          </p>
        </div>
      ) : (
        <>
          <ConfidenceChips chips={glance.confidenceChips} real={real.confidenceChips} onChange={setLevel} onReset={() => setOverrides({})} failed={previewFailed} />
          <GlanceGrid glance={glance} real={real} />
          <p style={{ margin: 0, padding: '0 8px', fontSize: 14, color: 'var(--steel)' }}>
            Bars are prep windows, not hours. Solid tiles are due dates. Select any bar to see its study blocks in Day by day.
          </p>
        </>
      )}
    </PageShell>
  )
}

/** Date -> "2026-12-07" (local). */
const toIso = (d: Date) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`

function Heading({ glance, today, picked }: { glance: GlanceData; today: string; picked: boolean }) {
  const start = parseLocal(glance.weekStart)
  // At a glance opens on the next busy week, not this one (F2 decision). Say so, so it doesn't look like a
  // wrong date (QA1 M5).
  const day = today.slice(0, 10)
  const thisWeek = glance.weeks.find((w) => w.weekStart <= day && day < toIso(addDays(parseLocal(w.weekStart), 7)))
  const ahead = !picked && thisWeek !== undefined && thisWeek.weekStart !== glance.weekStart
  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 4, maxWidth: 720 }}>
      <span style={{ fontSize: 14, fontWeight: 700, color: 'var(--steel)' }}>
        Week at a glance · {monthDay(start)} – {monthDay(addDays(start, 6))}
      </span>
      <h1 className="h1">{glance.headline.text}</h1>
      {glance.summary && <p style={{ margin: 0, fontSize: 16, color: 'var(--charcoal)' }}>{glance.summary}</p>}
      {ahead && <p className="meta" style={{ margin: 0 }}>Opens on your next busy week. Select This week to go back to now.</p>}
    </div>
  )
}

function HeadingSkeleton() {
  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 8, width: 520 }}>
      <h1 className="sr-only">Week at a glance</h1>
      <div aria-hidden="true" className="skeleton" style={{ height: 16, width: '40%' }} />
      <div aria-hidden="true" className="skeleton" style={{ height: 40, width: '80%' }} />
      <div aria-hidden="true" className="skeleton" style={{ height: 18 }} />
    </div>
  )
}

/** Loading: lane-shaped skeleton, no spinner. */
function GlanceSkeleton() {
  return (
    <div role="status" aria-label="Loading the week at a glance" aria-busy="true" className="glass" style={{ padding: '20px 20px 24px', display: 'flex', flexDirection: 'column', gap: 16 }}>
      {Array.from({ length: 6 }, (_, i) => (
        <div key={i} style={{ display: 'grid', gridTemplateColumns: '230px minmax(0,1fr)', gap: 16, alignItems: 'center' }}>
          <div className="skeleton" style={{ height: 34 }} />
          <div className="skeleton" style={{ height: 40, marginLeft: `${(i * 13) % 50}%`, width: `${30 + ((i * 17) % 40)}%` }} />
        </div>
      ))}
    </div>
  )
}
