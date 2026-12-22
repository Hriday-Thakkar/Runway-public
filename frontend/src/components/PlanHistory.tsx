import { useState } from 'react'
import { Icon } from '@/components/icons/Icon'
import { Button } from '@/components/ui/Button'
import { Modal } from '@/components/ui/Modal'
import type { PlanVersion } from '@/data/contract'
import { usePlanActions } from '@/data/usePlan'
import { useAction } from '@/lib/useAction'
import { whenLabel } from '@/lib/cards'

/** "Past changes" aside (DESIGN §3.27, plan history): 300px glass, version rows, restore with confirmation. Closed by default. */
export function PlanHistory({ versions, today, onClose }: { versions: PlanVersion[]; today: string; onClose: () => void }) {
  const current = versions.find((v) => v.current)
  const [pending, setPending] = useState<PlanVersion | null>(null)
  const [conflict, setConflict] = useState(false)
  const { restore } = usePlanActions()
  const run = useAction(async () => {
    if (!pending || !current) return
    try {
      await restore(pending.version, current.version)
      setPending(null)
    } catch (e) {
      if (e instanceof Error && e.message === 'plan_conflict') setConflict(true)
      throw e
    }
  })
  return (
    <aside id="plan-history" aria-labelledby="h-hist" className="glass" style={{ flex: '0 0 300px', boxSizing: 'content-box', padding: '22px 14px 14px', display: 'flex', flexDirection: 'column', gap: 6 }}>
      <div style={{ display: 'flex', alignItems: 'center', padding: '0 8px 6px' }}>
        <h2 id="h-hist" style={{ margin: 0, fontSize: 18, fontWeight: 600, color: 'var(--ink-deep)', flex: 1 }}>Past changes</h2>
        <button type="button" className="iconbtn" style={{ width: 36, height: 36 }} aria-label="Close past changes" onClick={onClose}>
          <Icon name="close" />
        </button>
      </div>
      {versions.map((v) => (
        <div
          key={v.version}
          style={{
            display: 'flex', flexDirection: 'column', gap: 6, padding: 14, borderRadius: 16,
            background: v.current ? 'rgba(255,255,255,.8)' : undefined, border: `1px solid ${v.current ? 'rgba(10,19,23,.08)' : 'transparent'}`,
          }}
        >
          <div style={{ display: 'flex', justifyContent: 'space-between', gap: 8, alignItems: 'baseline' }}>
            <span className="num" style={{ fontSize: 15, fontWeight: 700, color: 'var(--ink-deep)' }}>{v.version}</span>
            <span style={{ fontSize: 13, color: 'var(--steel)' }}>{whenLabel(v.createdAt, today)}</span>
          </div>
          <span style={{ fontSize: 14, color: 'var(--charcoal)' }}>{v.reason}</span>
          {v.current ? (
            <span style={{ fontSize: 13, fontWeight: 700, color: 'var(--success-text)' }}>Current plan</span>
          ) : (
            <Button sm className="self-start" onClick={() => { setConflict(false); setPending(v) }}>Restore {v.version}</Button>
          )}
        </div>
      ))}
      <Modal
        open={pending !== null}
        onOpenChange={(o) => !o && setPending(null)}
        title={pending ? `Restore ${pending.version}?` : 'Restore'}
        description={pending && current ? `Your plan goes back to ${pending.version}: "${pending.reason}" ${current.version} stays in your history, so you can switch back.` : undefined}
      >
        {run.error && (
          <p role="alert" style={{ margin: 0, fontSize: 14, color: 'var(--warn-text)' }}>
            {conflict ? 'Your plan changed since you opened this. Close it and try again.' : "Couldn't restore the plan. Your plan didn't change. Try again."}
          </p>
        )}
        <div style={{ display: 'flex', gap: 10, flexWrap: 'wrap' }}>
          <Button variant="ink" busy={run.busy} busyLabel="Restoring…" onClick={run.fire}>Restore {pending?.version}</Button>
          <Button disabled={run.busy} onClick={() => setPending(null)}>Cancel</Button>
        </div>
      </Modal>
    </aside>
  )
}
