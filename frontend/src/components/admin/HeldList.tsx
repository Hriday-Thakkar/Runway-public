import { useState } from 'react'
import { Link } from 'react-router-dom'
import { Button } from '@/components/ui/Button'
import { Modal } from '@/components/ui/Modal'
import type { HeldItem } from '@/data/contract'
import { useDecideHeld } from '@/data/useAdmin'

/**
 * Held for review (DESIGN §6 09): "{what} · student {id}", "Held because: …", Release / Discard.
 * Release closes the item at once (it is the reviewed path); Discard asks first because it can't be undone.
 * The server's release applies nothing (a held item stores no extraction), so the toast says "reviewed and closed",
 * not "applied" (threat model §6).
 */
export function HeldList({ items, limit, onToast }: { items: HeldItem[]; limit?: number; onToast: (m: string) => void }) {
  const decide = useDecideHeld()
  const [failed, setFailed] = useState<string | null>(null)
  const [discarding, setDiscarding] = useState<HeldItem | null>(null)
  const shown = limit ? items.slice(0, limit) : items
  const release = (h: HeldItem) => {
    setFailed(null)
    decide.mutate({ id: h.id, action: 'release' }, {
      onSuccess: () => onToast(`Released. ${h.what} is reviewed and closed, and the release is logged.`),
      onError: () => setFailed(h.id),
    })
  }
  return (
    <section aria-labelledby="h-held" className="glass" style={{ padding: '22px 16px 12px', display: 'flex', flexDirection: 'column' }}>
      <h2 id="h-held" className="h2" style={{ padding: '0 8px 8px' }}>Held for review</h2>
      {items.length === 0 && <p style={{ margin: 0, padding: '12px 8px', fontSize: 15, color: 'var(--charcoal)' }}>Nothing is held for review.</p>}
      <ul style={{ listStyle: 'none', margin: 0, padding: 0 }}>
        {shown.map((h) => {
          const busy = decide.isPending && decide.variables?.id === h.id
          return (
            <li key={h.id} style={{ display: 'grid', gridTemplateColumns: 'minmax(0,1fr) auto', gap: 16, alignItems: 'center', padding: '12px 8px' }}>
              <span style={{ display: 'flex', flexDirection: 'column', gap: 2 }}>
                <span style={{ fontSize: 16, fontWeight: 600, color: 'var(--ink-deep)' }}>{h.what} · student {h.student}</span>
                <span style={{ fontSize: 14, color: 'var(--charcoal)' }}>Held because: {h.why}</span>
                {failed === h.id && <span role="alert" style={{ fontSize: 14, color: 'var(--warn-text)' }}>Couldn't do that. Nothing changed. Try again.</span>}
              </span>
              <span style={{ display: 'flex', gap: 8 }}>
                <Button sm aria-label={`Release ${h.what}`} busy={busy && decide.variables?.action === 'release'} busyLabel="Releasing…" disabled={busy} onClick={() => release(h)}>Release</Button>
                <Button sm aria-label={`Discard ${h.what}`} disabled={busy} onClick={() => setDiscarding(h)}>Discard</Button>
              </span>
            </li>
          )
        })}
      </ul>
      {limit && items.length > limit && (
        <Link to="/admin/held" className="pill p-link sm" style={{ alignSelf: 'flex-start', margin: '4px 0 0' }}>See all {items.length} held items</Link>
      )}
      <DiscardModal item={discarding} onClose={() => setDiscarding(null)} onToast={onToast} />
    </section>
  )
}

function DiscardModal({ item, onClose, onToast }: { item: HeldItem | null; onClose: () => void; onToast: (m: string) => void }) {
  const decide = useDecideHeld()
  return (
    <Modal
      open={item !== null}
      onOpenChange={(o) => {
        if (!o) {
          decide.reset()
          onClose()
        }
      }}
      title={item ? `Discard ${item.what}?` : ''}
      description="Runway won't apply it, and the student's plan stays as it is. This can't be undone."
    >
      {decide.isError && <p role="alert" style={{ margin: 0, fontSize: 14, color: 'var(--warn-text)' }}>Couldn't discard it. Nothing changed. Try again.</p>}
      <div style={{ display: 'flex', gap: 8, justifyContent: 'flex-end' }}>
        <Button
          destructive
          busy={decide.isPending}
          busyLabel="Discarding…"
          onClick={() =>
            item &&
            decide.mutate({ id: item.id, action: 'discard' }, {
              onSuccess: () => {
                onToast(`Discarded. ${item.what} won't be applied.`)
                onClose()
              },
            })
          }
        >
          Discard
        </Button>
        <Button variant="ink" onClick={onClose}>Keep it held</Button>
      </div>
    </Modal>
  )
}
