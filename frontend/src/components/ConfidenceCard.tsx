import { useRef, useState } from 'react'
import { Button } from '@/components/ui/Button'
import { Modal } from '@/components/ui/Modal'
import type { ClassDetail } from '@/data/contract'
import { useSetConfidence } from '@/data/useClass'
import { LOCAL_ONLY } from '@/data/mode'

const f2 = (n: number) => n.toFixed(2)
const toH = (v: number) => Math.round(v * 100) // hundredths, so 0.85 − 0.75 compares exactly
// Raising the value (above what was set before, or above Runway's when nothing was) asks for
// confirmation: a higher value starts prep later, the riskier direction. Lowering it never asks
// (docs/confidence-spec.md R18).

/**
 * "How sure do you feel about …?" (DESIGN 03): native range 0–100 shown as 0.00–1.00, the blend
 * sentence live, saved when the student lets go (pointer up or key up).
 */
export function ConfidenceCard({ detail, confidence }: { detail: ClassDetail; confidence: NonNullable<ClassDetail['confidence']> }) {
  const { key, code } = detail.class
  const runway = confidence.value
  const saved = confidence.student
  const [value, setValue] = useState(toH(saved ?? runway))
  const [confirm, setConfirm] = useState(false)
  const [status, setStatus] = useState<'idle' | 'saving' | 'saved' | 'error'>('idle')
  const lastSaved = useRef(saved === null ? null : toH(saved))
  const set = useSetConfidence(key)

  const you = value / 100
  const blend = Math.round(((toH(runway) + value) / 2)) / 100
  const touched = saved !== null || value !== toH(runway)

  async function save(v: number) {
    setStatus('saving')
    try {
      await set(v / 100, runway)
      lastSaved.current = v
      setStatus('saved')
    } catch {
      setStatus('error')
    }
  }

  function commit() {
    if (value === lastSaved.current || (lastSaved.current === null && value === toH(runway))) return
    const before = lastSaved.current ?? toH(runway)
    if (value > before) setConfirm(true)
    else void save(value)
  }

  function cancel() {
    setConfirm(false)
    setValue(lastSaved.current ?? toH(runway))
  }

  const reasons = detail.why.filter((w) => w.dir === 'down').slice(0, 2)

  return (
    <section aria-labelledby="h-conf" className="glass" style={{ padding: 28, display: 'grid', gridTemplateColumns: 'minmax(0,1fr) minmax(0,1.2fr)', gap: 32, alignItems: 'center' }}>
      <div style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
        <h2 id="h-conf" className="h2">How sure do you feel about {code}?</h2>
        <p style={{ margin: 0, fontSize: 15, color: 'var(--charcoal)' }}>Your answer changes how early Runway starts your prep. It never changes your grade.</p>
      </div>
      <div style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
        <label htmlFor="conf" style={{ display: 'flex', justifyContent: 'space-between', fontSize: 14, color: 'var(--charcoal)' }}>
          <span aria-hidden="true">Not sure</span>
          <span style={{ fontWeight: 700, color: 'var(--ink-deep)' }}>
            <span className="sr-only">How sure you feel. </span>You: <span className="num">{f2(you)}</span>
          </span>
          <span aria-hidden="true">Very sure</span>
        </label>
        <input
          id="conf"
          className="range"
          type="range"
          min={0}
          max={100}
          step={1}
          value={value}
          aria-valuetext={`${f2(you)}, from 0 not sure to 1 very sure`}
          onChange={(e) => {
            setValue(Number(e.target.value))
            setStatus('idle')
          }}
          onPointerUp={commit}
          onKeyUp={(e) => ['ArrowLeft', 'ArrowRight', 'ArrowUp', 'ArrowDown', 'Home', 'End', 'PageUp', 'PageDown'].includes(e.key) && commit()}
        />
        <p className="num" style={{ margin: 0, fontSize: 15, color: 'var(--ink)' }}>
          {touched ? (
            <>Runway thinks <strong>{f2(runway)}</strong>. You said <strong>{f2(you)}</strong>. Planning uses <strong>{f2(blend)}</strong>.</>
          ) : (
            <>Runway thinks <strong>{f2(runway)}</strong>. Move the slider to say how sure you feel.</>
          )}
        </p>
        <p role="status" style={{ margin: 0, fontSize: 14, color: status === 'error' ? 'var(--warn-text)' : 'var(--steel)' }}>
          {status === 'saving' ? 'Saving…' : status === 'saved' ? `${LOCAL_ONLY ? 'Saved until you reload' : 'Saved'}. Planning uses ${f2(blend)}.` : status === 'error' ? "Couldn't save. Your plan didn't change. Try again." : ''}
        </p>
      </div>
      <Modal
        open={confirm}
        onOpenChange={(o) => !o && cancel()}
        title={`Use ${f2(blend)} for ${code}?`}
        description={`Runway thinks ${f2(runway)}. You said ${f2(you)}, which is higher. Planning would use the middle, ${f2(blend)}, so your prep starts a little later.`}
      >
        {reasons.length > 0 && (
          <div className="well" style={{ padding: '14px 16px', display: 'flex', flexDirection: 'column', gap: 6 }}>
            <span className="cap" style={{ margin: 0 }}>Why Runway is lower</span>
            <ul style={{ margin: 0, paddingLeft: 18, fontSize: 15, color: 'var(--ink)' }}>
              {reasons.map((r) => <li key={r.text}>{r.text}</li>)}
            </ul>
          </div>
        )}
        <div style={{ display: 'flex', gap: 10, flexWrap: 'wrap' }}>
          <Button variant="ink" onClick={() => { setConfirm(false); void save(value) }}>Use {f2(blend)}</Button>
          <Button onClick={cancel}>Cancel</Button>
        </div>
      </Modal>
    </section>
  )
}
