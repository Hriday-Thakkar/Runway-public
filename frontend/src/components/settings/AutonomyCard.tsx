import { useState } from 'react'
import { RadioPills } from '@/components/ui/RadioPills'
import type { Autonomy, Settings } from '@/data/contract'
import { useSettingsActions } from '@/data/useSettings'
import { LOCAL_ONLY } from '@/data/mode'

const OPTIONS: { value: Autonomy; label: string; help: string }[] = [
  { value: 'do_and_tell', label: 'Do it and tell me', help: 'When a date or grade changes, Runway updates your plan right away and leaves a card saying what changed and why. You can undo any change.' },
  { value: 'ask_first', label: 'Ask me first', help: 'Runway shows the change it would make and waits. Your plan only changes after you say yes.' },
]

/** Autonomy (no mock-up; DESIGN §3.40): radio pills that save on change, with a quiet status line. */
export function AutonomyCard({ settings }: { settings: Settings }) {
  const { setAutonomy } = useSettingsActions()
  const [status, setStatus] = useState<'saving' | 'saved' | 'failed' | null>(null)
  const current = OPTIONS.find((o) => o.value === settings.autonomy) ?? OPTIONS[0]
  const choose = async (value: Autonomy) => {
    if (value === settings.autonomy || status === 'saving') return
    setStatus('saving')
    try {
      await setAutonomy({ autonomy: value })
      setStatus('saved')
    } catch {
      setStatus('failed')
    }
  }
  return (
    <section aria-labelledby="h-autonomy" className="glass" style={{ padding: 28, display: 'flex', flexDirection: 'column', gap: 16 }}>
      <div>
        <h2 id="h-autonomy" className="h2">When something changes</h2>
        <p style={{ margin: '4px 0 0', fontSize: 15, color: 'var(--charcoal)' }}>Choose how much Runway does on its own. You can change this any time.</p>
      </div>
      <RadioPills<Autonomy> label="When something changes" value={settings.autonomy} onChange={(v) => void choose(v)} options={OPTIONS} />
      <p style={{ margin: 0, fontSize: 15, color: 'var(--ink)' }}>{current.help}</p>
      <p role="status" style={{ margin: 0, fontSize: 14, color: status === 'failed' ? 'var(--warn-text)' : 'var(--steel)', minHeight: 21 }}>
        {status === 'saving' ? 'Saving…' : status === 'saved' ? (LOCAL_ONLY ? 'Saved until you reload.' : 'Saved.') : status === 'failed' ? "Couldn't save. Your setting didn't change. Try again." : ''}
      </p>
    </section>
  )
}
