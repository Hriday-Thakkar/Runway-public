import type { ClassKey, ClassLabel, Glance } from '@/data/contract'
import { useClassColor } from '@/data/useClassColor'
import { useClasses } from '@/data/useHome'
import { Button } from '@/components/ui/Button'

const NEXT: Record<ClassLabel, ClassLabel> = { 'Needs attention': 'On track', 'On track': 'Strong', Strong: 'Needs attention' }

/**
 * What-if chips above the glance grid (DESIGN §4.4): each click cycles a class Needs attention →
 * On track → Strong. A changed chip gets a 2px ink border; Reset appears once anything changed.
 * Chips show the course prefix ("COMPSCI"); when two classes share it, both show their full code
 * ("COMPSCI 620", "COMPSCI 639") so each chip names one class, and the preview line uses the same name.
 */
export function ConfidenceChips({
  chips, real, onChange, onReset, failed,
}: {
  chips: Glance['confidenceChips']
  real: Glance['confidenceChips']
  onChange: (key: ClassKey, label: ClassLabel) => void
  onReset: () => void
  failed: boolean
}) {
  const color = useClassColor()
  const { data: classes } = useClasses()
  const shared = new Set(chips.map((c) => c.name).filter((n, i, all) => all.indexOf(n) !== i))
  const nameOf = (c: (typeof chips)[number]) =>
    shared.has(c.name) ? (classes?.classes.find((k) => k.key === c.classKey)?.code ?? `${c.name} (${c.classKey})`) : c.name
  const realOf = (key: ClassKey) => real.find((c) => c.classKey === key)?.label
  const changed = chips.filter((c) => c.label !== realOf(c.classKey))
  const message = failed
    ? "Couldn't show that preview. Your plan didn't change. Try again."
    : changed.length > 0
      ? `Preview only: ${changed.map((c) => `${nameOf(c)} as ${c.label}`).join(', ')}. Your real plan doesn't change.`
      : ''
  return (
    <section aria-label="Confidence by class" className="glass" style={{ padding: '16px 20px', display: 'flex', flexWrap: 'wrap', gap: '10px 14px', alignItems: 'center' }}>
      <span style={{ fontSize: 14, color: 'var(--charcoal)', marginRight: 4 }}>
        <strong style={{ color: 'var(--ink-deep)' }}>Lower confidence starts prep earlier.</strong> Select a class to try another level.
      </span>
      {chips.map((c) => {
        const isChanged = c.label !== realOf(c.classKey)
        return (
          <button
            key={c.classKey}
            type="button"
            className="pill sm p-ghost"
            aria-label={`${nameOf(c)} · ${c.label} confidence${isChanged ? ` (yours is ${realOf(c.classKey)})` : ''}. Select to change.`}
            onClick={() => onChange(c.classKey, NEXT[c.label])}
            style={isChanged ? { borderColor: 'var(--ink-deep)' } : undefined}
          >
            <span className="dot" aria-hidden="true" style={{ background: color(c.classKey) }} />
            {nameOf(c)} · {c.label}
          </button>
        )
      })}
      {changed.length > 0 && (
        <Button variant="link" sm onClick={onReset}>Reset</Button>
      )}
      <p role="status" className={message ? undefined : 'sr-only'} style={{ flexBasis: '100%', margin: 0, fontSize: 13, color: failed ? 'var(--warn-text)' : 'var(--steel)' }}>
        {message}
      </p>
    </section>
  )
}
