import { useState, type ReactNode } from 'react'
import { useParams } from 'react-router-dom'
import { AdminShell } from '@/components/admin/AdminShell'
import { EvalCard } from '@/components/admin/EvalCard'
import { HeldList } from '@/components/admin/HeldList'
import { RunsTable } from '@/components/admin/RunsTable'
import { StatCard } from '@/components/admin/StatCard'
import { UsageCard } from '@/components/admin/UsageCard'
import { pct } from '@/components/admin/pct'
import { Button } from '@/components/ui/Button'
import { Toast } from '@/components/ui/Toast'
import type { AdminStats } from '@/data/contract'
import { useAdminStats, useEvals, useHeld, useRuns, useUsage } from '@/data/useAdmin'
import { clockShort, parseLocal } from '@/lib/format'
import { usePageTitle } from '@/lib/usePageTitle'

type Section = 'runs' | 'held' | 'usage' | 'evals'
const TITLES: Record<Section, string> = { runs: 'Agent runs', held: 'Held for review', usage: 'Model usage', evals: 'Evaluation' }

/** 09 Admin console (DESIGN §6 09): Runs (the mock-up), Held, Usage and Evals pages under one nav. */
export function Admin() {
  const { section: raw } = useParams()
  const section: Section = raw === 'held' || raw === 'usage' || raw === 'evals' ? raw : 'runs'
  const stats = useAdminStats()
  const [toast, setToast] = useState<string | null>(null)
  usePageTitle(`Admin · ${TITLES[section]}`)
  return (
    <AdminShell example={stats.data?.example ?? false}>
      <header style={{ padding: '12px 8px 0' }}>
        <h1 style={{ margin: 0, fontSize: 36, lineHeight: 1.2, fontWeight: 600, letterSpacing: '-.7px', color: 'var(--ink-deep)' }}>{TITLES[section]}</h1>
      </header>
      {section === 'runs' && <RunsPage stats={stats} onToast={setToast} />}
      {section === 'held' && <HeldPage onToast={setToast} />}
      {section === 'usage' && <UsagePage stats={stats} />}
      {section === 'evals' && <EvalsPage />}
      <Toast message={toast} onDone={() => setToast(null)} />
    </AdminShell>
  )
}

type StatsQ = ReturnType<typeof useAdminStats>

function Stats({ s }: { s: AdminStats }) {
  const since = s.heldNewSince ? `${s.heldNewSince.count} new since ${clockShort(parseLocal(s.heldNewSince.at))}` : 'none new today'
  return (
    <div style={{ display: 'grid', gridTemplateColumns: 'repeat(4, minmax(0, 1fr))', gap: 16 }}>
      <StatCard caption="AGENT RUNS TODAY" figure={s.runsToday.toLocaleString('en-US')} meta={`${s.finishedPct}% finished`} />
      <StatCard caption="LATENCY" figure={`${s.latencyP50s} s`} meta={`p50 · p95 ${s.latencyP95s} s`} />
      <StatCard caption="MODEL USAGE" figure={`${s.tokensToday} tokens`} meta={`about $${s.costToday} today`} />
      <StatCard caption="HELD FOR REVIEW" figure={String(s.held)} meta={since} />
    </div>
  )
}

function RunsPage({ stats, onToast }: { stats: StatsQ; onToast: (m: string) => void }) {
  const runs = useRuns()
  const held = useHeld()
  const evals = useEvals()
  return (
    <>
      <Loaded q={stats} label="the numbers" rows={1}>{(s) => <Stats s={s} />}</Loaded>
      <Loaded q={runs} label="recent runs">{(r) => <RunsTable runs={r.runs} initiallyOpen={r.runs[0]?.id} />}</Loaded>
      <div style={{ display: 'grid', gridTemplateColumns: 'minmax(0, 1.3fr) minmax(0, 1fr)', gap: 16, alignItems: 'start' }}>
        <Loaded q={held} label="held items">{(h) => <HeldList items={h.items} limit={3} onToast={onToast} />}</Loaded>
        <Loaded q={evals} label="the evaluation">{(e) => <EvalCard e={e} />}</Loaded>
      </div>
    </>
  )
}

function HeldPage({ onToast }: { onToast: (m: string) => void }) {
  const held = useHeld()
  return (
    <>
      <p style={{ margin: '-16px 8px 0', fontSize: 16, color: 'var(--charcoal)' }}>Runway held these instead of acting. Release applies one and logs that you did; Discard drops it.</p>
      <Loaded q={held} label="held items">{(h) => <HeldList items={h.items} onToast={onToast} />}</Loaded>
    </>
  )
}

function UsagePage({ stats }: { stats: StatsQ }) {
  const usage = useUsage()
  return (
    <>
      <Loaded q={stats} label="the numbers" rows={1}>{(s) => <Stats s={s} />}</Loaded>
      <Loaded q={usage} label="usage">{(u) => <UsageCard u={u} />}</Loaded>
    </>
  )
}

function EvalsPage() {
  const evals = useEvals()
  return (
    <Loaded q={evals} label="the evaluation">
      {(e) => (
        <>
          <p style={{ margin: '-16px 8px 0', fontSize: 16, color: 'var(--charcoal)' }}>
            {e.total} cases run against the real model; {e.passed} passed ({pct(e.passed, e.total)}). Security cases are attacks hidden in announcements.
          </p>
          <EvalCard e={e} title="Results by kind of case" />
          <section aria-labelledby="h-fail" className="glass" style={{ padding: '22px 24px 16px', display: 'flex', flexDirection: 'column', gap: 8 }}>
            <h2 id="h-fail" className="h2">Cases that failed</h2>
            {e.failures.length === 0 ? (
              <p style={{ margin: 0, fontSize: 15, color: 'var(--charcoal)' }}>Every case passed.</p>
            ) : (
              <ul style={{ listStyle: 'none', margin: 0, padding: 0 }}>
                {e.failures.map((f) => (
                  <li key={f.id} style={{ display: 'grid', gridTemplateColumns: '110px minmax(0,1fr)', gap: 12, padding: '12px 0', borderTop: '1px solid var(--divider)', fontSize: 15 }}>
                    <span style={{ fontFamily: 'var(--mono)', fontSize: 13 }}>{f.id}</span>
                    <span>{f.note}</span>
                  </li>
                ))}
              </ul>
            )}
          </section>
        </>
      )}
    </Loaded>
  )
}

/** Skeleton while loading, an inline error with Try again on failure, else the content. */
function Loaded<T>({ q, label, rows = 3, children }: { q: { data: T | undefined; isPending: boolean; isError: boolean; refetch: () => unknown }; label: string; rows?: number; children: (d: T) => ReactNode }) {
  if (q.isPending) {
    return (
      <div role="status" aria-label={`Loading ${label}`} aria-busy="true" className="glass" style={{ padding: 24, display: 'flex', flexDirection: 'column', gap: 12 }}>
        {Array.from({ length: rows }, (_, i) => <span key={i} className="skeleton" style={{ height: 18, width: `${80 - i * 15}%` }} />)}
      </div>
    )
  }
  if (q.isError || q.data === undefined) {
    return (
      <div className="glass" style={{ padding: 24, display: 'flex', flexDirection: 'column', gap: 12, alignItems: 'flex-start' }}>
        <p role="alert" style={{ margin: 0, fontSize: 15, color: 'var(--charcoal)' }}>Couldn't load {label}. Try again.</p>
        <Button sm onClick={() => void q.refetch()}>Try again</Button>
      </div>
    )
  }
  return <>{children(q.data)}</>
}
