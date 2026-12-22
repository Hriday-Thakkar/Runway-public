import { useState } from 'react'
import { RadioPills } from '@/components/ui/RadioPills'
import type { CanvasFiles, MaxFileMb, Settings } from '@/data/contract'
import { LOCAL_ONLY } from '@/data/mode'
import { useSettings, useSettingsActions } from '@/data/useSettings'

const WHAT: { value: CanvasFiles; label: string; help: string }[] = [
  { value: 'syllabus', label: 'Only the syllabus', help: 'Runway reads your syllabus for dates and grade weights. It never opens your other course files.' },
  { value: 'course_files', label: 'Syllabus and course files', help: 'Runway also reads your slides, notes and study guides so it can make practice questions from them. It keeps only the text, never the file.' },
]
const SIZES: { value: string; label: string }[] = [
  { value: '2', label: '2 MB' },
  { value: '5', label: '5 MB' },
  { value: '10', label: '10 MB' },
]

/**
 * Which Canvas files Runway may read (DESIGN §3.62): one choice for every class, made at setup and
 * changed here any time. Radio pills that save on change, like Autonomy. Going back to the syllabus
 * deletes the text Runway kept from course files.
 */
export function CanvasFilesCard({ settings, setup = false }: { settings: Settings; setup?: boolean }) {
  const { saveSettings: save } = useSettingsActions()
  const [status, setStatus] = useState<'saving' | 'saved' | 'failed' | null>(null)
  const current = WHAT.find((o) => o.value === settings.canvasFiles) ?? WHAT[0]
  const change = async (patch: { canvasFiles?: CanvasFiles; maxFileMb?: MaxFileMb }) => {
    if (status === 'saving') return
    setStatus('saving')
    try {
      await save(patch)
      setStatus('saved')
    } catch {
      setStatus('failed')
    }
  }
  return (
    <section aria-labelledby="h-files" className="glass" style={{ padding: setup ? 24 : 28, display: 'flex', flexDirection: 'column', gap: 14 }}>
      <div>
        <h2 id="h-files" className="h2" style={setup ? { fontSize: 18 } : undefined}>Canvas files</h2>
        <p style={{ margin: '4px 0 0', fontSize: 15, color: 'var(--charcoal)' }}>
          Choose what Runway may read from your classes. This applies to every class{setup ? ', and you can change it in Settings.' : '.'}
        </p>
      </div>
      <RadioPills<CanvasFiles> label="Files Runway may read" value={settings.canvasFiles} onChange={(v) => v !== settings.canvasFiles && void change({ canvasFiles: v })} options={WHAT} />
      <p style={{ margin: 0, fontSize: 15, color: 'var(--ink)' }}>{current.help}</p>
      {settings.canvasFiles === 'course_files' && (
        <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
          <span style={{ fontSize: 14, fontWeight: 600, color: 'var(--ink-deep)' }}>Largest file it may download</span>
          <RadioPills label="Largest file it may download" value={String(settings.maxFileMb)} onChange={(v) => Number(v) !== settings.maxFileMb && void change({ maxFileMb: Number(v) as MaxFileMb })} options={SIZES} />
          <p className="meta" style={{ margin: 0 }}>Larger files are skipped. Runway reads a few files at each sync, so a big class fills in over a day or two.</p>
        </div>
      )}
      <p aria-live="polite" data-testid="files-status" style={{ margin: 0, fontSize: 14, color: status === 'failed' ? 'var(--warn-text)' : 'var(--steel)', minHeight: 21 }}>
        {status === 'saving' ? 'Saving…' : status === 'saved' ? (LOCAL_ONLY ? 'Saved until you reload.' : 'Saved.') : status === 'failed' ? "Couldn't save. Your setting didn't change. Try again." : ''}
      </p>
    </section>
  )
}

/** The same card on the Connect page, loading its own settings; nothing shows until they load. */
export function CanvasFilesSetup() {
  const q = useSettings()
  return q.data ? <CanvasFilesCard settings={q.data} setup /> : null
}
