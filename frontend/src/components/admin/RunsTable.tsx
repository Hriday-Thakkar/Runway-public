import { useState } from 'react'
import type { AdminRun } from '@/data/contract'
import { useTrace } from '@/data/useAdmin'
import { clock, parseLocal } from '@/lib/format'

const COLS = '110px 120px minmax(0,1fr) 140px 80px 90px'
const mono = { fontFamily: 'var(--mono)', fontSize: 13 } as const

/** Recent runs (DESIGN §6 09): each row is a button (`aria-expanded`) that opens its numbered trace in a well. */
export function RunsTable({ runs, initiallyOpen }: { runs: AdminRun[]; initiallyOpen?: string }) {
  const [open, setOpen] = useState<Set<string>>(() => new Set(initiallyOpen ? [initiallyOpen] : []))
  const toggle = (id: string) =>
    setOpen((s) => {
      const n = new Set(s)
      if (n.has(id)) n.delete(id)
      else n.add(id)
      return n
    })
  return (
    <section aria-labelledby="h-runs" className="glass" style={{ padding: '22px 16px 12px', display: 'flex', flexDirection: 'column' }}>
      <h2 id="h-runs" className="h2" style={{ padding: '0 8px 10px' }}>Recent runs</h2>
      <div aria-hidden="true" style={{ display: 'grid', gridTemplateColumns: COLS, gap: 12, padding: '0 8px 8px', fontSize: 12, fontWeight: 700, color: 'var(--steel)' }}>
        <span>RUN</span><span>STUDENT</span><span>TRIGGER</span><span>RESULT</span><span style={{ textAlign: 'right' }}>TIME</span><span style={{ textAlign: 'right' }}>AT</span>
      </div>
      {runs.length === 0 && <p style={{ margin: 0, padding: '13px 8px', borderTop: '1px solid var(--divider)', fontSize: 15, color: 'var(--charcoal)' }}>No runs yet today.</p>}
      {runs.map((r) => (
        <Row key={r.id} run={r} open={open.has(r.id)} onToggle={() => toggle(r.id)} />
      ))}
    </section>
  )
}

function Row({ run, open, onToggle }: { run: AdminRun; open: boolean; onToggle: () => void }) {
  const trace = useTrace(run.id, open)
  const traceId = `trace-${run.id}`
  return (
    <div style={{ borderTop: '1px solid var(--divider)' }}>
      <button
        type="button"
        className="row"
        aria-expanded={open}
        aria-controls={open ? traceId : undefined}
        aria-label={`Run ${run.id}, student ${run.student}, ${run.trigger}, ${run.result}, ${run.seconds} s, ${clock(parseLocal(run.at))}`}
        onClick={onToggle}
        style={{ width: '100%', display: 'grid', gridTemplateColumns: COLS, gap: 12, alignItems: 'center', padding: '13px 8px', background: 'transparent', border: 0, font: 'inherit', fontSize: 14, color: 'var(--ink)', textAlign: 'left', cursor: 'pointer', minHeight: 44, borderRadius: 12 }}
      >
        <span style={mono}>{run.id}</span>{' '}
        <span style={{ ...mono, color: 'var(--steel)' }}>student {run.student}</span>{' '}
        <span>{run.trigger}</span>{' '}
        <span style={{ fontWeight: 600, color: run.held ? 'var(--warn-text)' : 'var(--ink)' }}>{run.result}</span>{' '}
        <span className="num" style={{ textAlign: 'right' }}>{run.seconds} s</span>{' '}
        <span className="num" style={{ textAlign: 'right', color: 'var(--steel)' }}>{clock(parseLocal(run.at))}</span>
      </button>
      {open && (
        <div id={traceId}>
          {trace.isPending && <p role="status" style={{ margin: '0 8px 14px', fontSize: 14, color: 'var(--steel)' }}>Loading the trace…</p>}
          {trace.isError && <p role="alert" style={{ margin: '0 8px 14px', fontSize: 14, color: 'var(--warn-text)' }}>Couldn't load this trace. Close and open the row to try again.</p>}
          {trace.data && (
            <ol aria-label={`Trace for ${run.id}`} style={{ listStyle: 'decimal', margin: '0 8px 14px', padding: '14px 16px 14px 40px', borderRadius: 14, background: 'rgba(255,255,255,.75)', border: '1px solid rgba(10,19,23,.06)', fontFamily: 'var(--mono)', fontSize: 13, lineHeight: 1.8, color: 'var(--ink)' }}>
              {trace.data.steps.map((s, i) => {
                const refused = s.startsWith('REFUSED')
                return <li key={i} style={refused ? { color: 'var(--warn-text)', fontWeight: 700 } : undefined}>{s}</li>
              })}
            </ol>
          )}
        </div>
      )}
    </div>
  )
}
