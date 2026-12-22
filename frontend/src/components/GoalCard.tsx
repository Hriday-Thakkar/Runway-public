import { useRef, useState } from 'react'
import { Button } from '@/components/ui/Button'
import { SegmentedToggle } from '@/components/ui/Tabs'
import type { ClassDetail, GoalLetter } from '@/data/contract'
import { GOAL_FLOORS } from '@/data/classes'
import { useSetGoal } from '@/data/useClass'
import { LOCAL_ONLY } from '@/data/mode'

const GOAL_LETTERS = Object.keys(GOAL_FLOORS) as GoalLetter[]

/** The letters a student can aim for in this class, with their percents: the class's own syllabus
 *  scale when it has one (A5), else UW's. A letter its scale does not have is not offered. */
function optionsFor(detail: ClassDetail): { letter: GoalLetter; pct: number }[] {
  const defaults = GOAL_LETTERS.map((letter) => ({ letter, pct: GOAL_FLOORS[letter] }))
  const scale = detail.syllabus?.scale
  if (scale?.source !== 'syllabus') return defaults
  const own = scale.cutoffs.filter((c) => (GOAL_LETTERS as string[]).includes(c.letter)).map((c) => ({ letter: c.letter as GoalLetter, pct: c.minPct }))
  return own.length ? own : defaults
}

/**
 * "Set your goal for …" (DESIGN §3.58): the letter the student is aiming for, as a segmented
 * control of letters (`aria-pressed` buttons), the percent in a line under it, plus one primary "Save goal". The server derives the percent
 * from the letter. Saving re-rates the class and re-plans, so nothing is saved on a mere click.
 */
export function GoalCard({ detail }: { detail: ClassDetail }) {
  const { key, code } = detail.class
  const saved = detail.goal?.letter ?? ''
  const options = optionsFor(detail)
  const [pick, setPick] = useState<string>(saved)
  const [sent, setSent] = useState('') // the letter the last save sent, for the status line
  const [status, setStatus] = useState<'idle' | 'saving' | 'saved' | 'error'>('idle')
  const lock = useRef(false)
  const set = useSetGoal(key)
  const changed = pick !== '' && pick !== saved

  async function save() {
    if (lock.current || !changed) return // a second press while saving is ignored
    lock.current = true
    setSent(pick)
    setStatus('saving')
    try {
      await set(pick as GoalLetter)
      setStatus('saved')
    } catch {
      setStatus('error')
    } finally {
      lock.current = false
    }
  }

  return (
    <section aria-labelledby="h-goal" className="glass stack-sm" style={{ padding: 28, display: 'grid', gridTemplateColumns: 'minmax(0,1fr) minmax(0,1.2fr)', gap: 32, alignItems: 'center' }}>
      <div style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
        <h2 id="h-goal" className="h2">{detail.goal ? `Your goal for ${code}` : `Set your goal for ${code}`}</h2>
        <p style={{ margin: 0, fontSize: 15, color: 'var(--charcoal)' }}>
          {detail.goal
            ? 'Runway rates this class against your goal and plans your prep to match. You can change it any time.'
            : 'Runway rates this class against your goal and plans your prep to match. Until you pick one, it uses a default target.'}
        </p>
      </div>
      <div style={{ display: 'flex', flexDirection: 'column', gap: 12, alignItems: 'flex-start' }}>
        <SegmentedToggle
          label={`Goal for ${code}`}
          value={pick}
          onChange={(v) => {
            if (lock.current) return // the letters are fixed while a save is running
            setPick(v)
            setStatus('idle')
          }}
          items={options.map((o) => ({ value: o.letter, label: o.letter }))}
        />
        <p style={{ margin: 0, fontSize: 14, color: 'var(--charcoal)' }}>
          {options.some((o) => o.letter === pick) ? `${pick} means ${options.find((o) => o.letter === pick)!.pct}% or higher in the class.` : 'Pick the letter you are aiming for.'}
        </p>
        <Button variant="ink" disabled={!changed} busy={status === 'saving'} busyLabel="Saving…" onClick={() => void save()}>
          Save goal
        </Button>
        <p role="status" style={{ margin: 0, fontSize: 14, color: status === 'error' ? 'var(--warn-text)' : 'var(--steel)' }}>
          {status === 'saved'
            ? `${LOCAL_ONLY ? 'Saved until you reload' : 'Saved'}. ${code} is now rated against your ${sent} goal.`
            : status === 'error'
              ? "Couldn't save your goal. Nothing changed. Try again."
              : ''}
        </p>
      </div>
    </section>
  )
}
