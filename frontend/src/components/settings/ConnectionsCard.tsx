import { useState } from 'react'
import { Button, LinkButton } from '@/components/ui/Button'
import { Modal } from '@/components/ui/Modal'
import type { Device, Settings } from '@/data/contract'
import { useDevices, useSettingsActions } from '@/data/useSettings'
import { recentLabel } from '@/lib/format'
import { useAction } from '@/lib/useAction'

/** Connections (no mock-up; DESIGN §3.39): Canvas through the browser extension, paired browsers. */
export function ConnectionsCard({ settings, today }: { settings: Settings; today: string }) {
  const devices = useDevices()
  const [removing, setRemoving] = useState<Device | null>(null)
  const list = devices.data?.devices ?? []
  return (
    <section aria-labelledby="h-canvas" className="glass" style={{ padding: '24px 20px 20px', display: 'flex', flexDirection: 'column', gap: 6 }}>
      <div style={{ padding: '0 8px 6px' }}>
        <h2 id="h-canvas" className="h2">Canvas</h2>
        <p style={{ margin: '4px 0 0', fontSize: 15, color: 'var(--charcoal)' }}>
          Runway reads {settings.canvas.host} through the browser extension on your computer. It never sees your Canvas password.
          {settings.canvas.lastSyncAt ? ` Last sync ${recentLabel(settings.canvas.lastSyncAt, today)}.` : ''}
        </p>
      </div>
      <h3 id="h-devices" className="cap" style={{ margin: '6px 8px 0' }}>PAIRED BROWSERS</h3>
      {devices.isLoading ? (
        <div aria-hidden="true" className="skeleton" style={{ height: 44, margin: '8px' }} />
      ) : devices.isError ? (
        <p role="alert" style={{ margin: '4px 8px', fontSize: 14, color: 'var(--warn-text)' }}>Couldn't load your paired browsers. Try again.</p>
      ) : list.length === 0 ? (
        <p className="meta" style={{ margin: '4px 8px' }}>No browser is paired, so Runway can't read Canvas right now.</p>
      ) : (
        <ul aria-labelledby="h-devices" style={{ listStyle: 'none', margin: 0, padding: 0 }}>
          {list.map((d) => (
            <li key={d.id} className="row" style={{ display: 'grid', gridTemplateColumns: 'minmax(0,1fr) auto', gap: 14, alignItems: 'center', padding: '12px 8px' }}>
              <span style={{ display: 'flex', flexDirection: 'column' }}>
                <span style={{ fontSize: 16, fontWeight: 600, color: 'var(--ink-deep)' }}>{d.name}</span>
                <span style={{ fontSize: 14, color: 'var(--steel)' }}>{d.lastSeenAt ? `Last seen ${recentLabel(d.lastSeenAt, today)}` : 'Not seen yet'}</span>
              </span>
              <Button sm aria-label={`Remove ${d.name}`} onClick={() => setRemoving(d)}>Remove</Button>
            </li>
          ))}
        </ul>
      )}
      <div style={{ padding: '12px 8px 0' }}>
        <LinkButton to="/connect">Pair a browser</LinkButton>
      </div>
      <RemoveModal device={removing} onClose={() => setRemoving(null)} />
    </section>
  )
}

function RemoveModal({ device, onClose }: { device: Device | null; onClose: () => void }) {
  const { forgetDevice } = useSettingsActions()
  const act = useAction(async () => {
    if (!device) return
    await forgetDevice(device.id)
    onClose()
  })
  return (
    <Modal
      open={device !== null}
      onOpenChange={(o) => !o && onClose()}
      title={device ? `Remove ${device.name}?` : 'Remove this browser?'}
      description="Runway stops reading Canvas from this browser until you pair it again. Your plan and history stay."
    >
      {act.error && <p role="alert" style={{ margin: 0, fontSize: 14, color: 'var(--warn-text)' }}>Couldn't remove the browser. Nothing changed. Try again.</p>}
      <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
        <Button variant="ink" busy={act.busy} busyLabel="Removing…" onClick={act.fire}>Remove</Button>
        <Button onClick={onClose}>Cancel</Button>
      </div>
    </Modal>
  )
}
