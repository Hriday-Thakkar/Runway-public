import { useState } from 'react'
import { Button } from '@/components/ui/Button'
import { Modal } from '@/components/ui/Modal'
import { TextField } from '@/components/ui/TextField'
import type { Settings } from '@/data/contract'
import { useAuthActions } from '@/data/useAuth'
import { useSettingsActions } from '@/data/useSettings'
import { useAction } from '@/lib/useAction'

const COLS = '160px minmax(0,1fr) minmax(0,1fr)'

/** "What Runway stores" (DESIGN §6 07): SOURCE / STORED / NEVER, provider line, download and delete. */
export function StoredDataCard({ settings }: { settings: Settings }) {
  const { download } = useSettingsActions()
  const [deleting, setDeleting] = useState(false)
  const [saved, setSaved] = useState(false)
  const save = useAction(async () => {
    setSaved(false)
    const blob = await download()
    const url = URL.createObjectURL(blob)
    const a = document.createElement('a')
    a.href = url
    a.download = 'runway-my-data.json'
    a.click()
    URL.revokeObjectURL(url)
    setSaved(true) // QA1 M9: the browser saves the file quietly, so say where it went
  })
  const provider = `AI provider: ${settings.provider.name}.${settings.provider.note ? ` ${settings.provider.note}` : ''}`
  return (
    <section aria-labelledby="h-store" className="glass" style={{ padding: '24px 20px 20px', display: 'flex', flexDirection: 'column', gap: 6 }}>
      <div style={{ padding: '0 8px 6px' }}>
        <h2 id="h-store" className="h2">What Runway stores</h2>
        <p style={{ margin: '4px 0 0', fontSize: 14, color: 'var(--steel)' }}>{provider}</p>
      </div>
      <div role="table" aria-labelledby="h-store">
        <div role="row" style={{ display: 'grid', gridTemplateColumns: COLS, gap: 16, padding: '0 8px 6px', fontSize: 12, fontWeight: 700, color: 'var(--steel)' }}>
          <span role="columnheader">SOURCE</span>
          <span role="columnheader">STORED</span>
          <span role="columnheader">NEVER</span>
        </div>
        {settings.stored.map((r) => (
          <div key={r.source} role="row" className="row" style={{ display: 'grid', gridTemplateColumns: COLS, gap: 16, padding: '14px 8px', fontSize: 14 }}>
            <span role="rowheader" style={{ fontWeight: 700, color: 'var(--ink-deep)' }}>{r.source}</span>
            <span role="cell" style={{ color: 'var(--ink)' }}>{r.stored}</span>
            <span role="cell" style={{ color: 'var(--steel)' }}>{r.never}</span>
          </div>
        ))}
      </div>
      <p role="status" style={{ margin: '0 8px', fontSize: 14, color: 'var(--steel)' }}>{saved && !save.error ? 'Saved runway-my-data.json to your downloads.' : ''}</p>
      {save.error && <p role="alert" style={{ margin: '0 8px', fontSize: 14, color: 'var(--warn-text)' }}>Couldn't download your data. Try again.</p>}
      <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', padding: '12px 8px 0' }}>
        <Button busy={save.busy} busyLabel="Preparing…" onClick={save.fire}>Download my data</Button>
        <Button destructive onClick={() => setDeleting(true)}>Delete everything…</Button>
      </div>
      <DeleteModal open={deleting} onClose={() => setDeleting(false)} />
    </section>
  )
}

/** Type DELETE to confirm (INTERACTIONS 07). On success the student is signed out and lands on /login. */
function DeleteModal({ open, onClose }: { open: boolean; onClose: () => void }) {
  const { deleteAll } = useSettingsActions()
  const { signOut } = useAuthActions()
  const [typed, setTyped] = useState('')
  const act = useAction(async () => {
    await deleteAll()
    await signOut('deleted')
  })
  const close = () => {
    setTyped('')
    onClose()
  }
  const ready = typed === 'DELETE'
  return (
    <Modal
      open={open}
      onOpenChange={(o) => !o && close()}
      title="Delete everything?"
      description="This deletes your classes, plans, decisions, sharing and settings from Runway, and signs you out. It can't be undone. Download your data first if you want a copy."
    >
      <TextField label="Type DELETE to confirm" value={typed} onChange={(e) => setTyped(e.target.value)} autoComplete="off" spellCheck={false} />
      {act.error && <p role="alert" style={{ margin: 0, fontSize: 14, color: 'var(--warn-text)' }}>Couldn't delete your data. Nothing was deleted. Try again.</p>}
      <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
        <Button destructive disabled={!ready} busy={act.busy} busyLabel="Deleting…" onClick={act.fire}>Delete everything</Button>
        <Button variant="ink" onClick={close}>Keep my data</Button>
      </div>
    </Modal>
  )
}
