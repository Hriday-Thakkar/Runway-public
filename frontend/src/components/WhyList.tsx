import { Icon } from '@/components/icons/Icon'
import type { WhyRow } from '@/data/contract'

const DIR = {
  up: { icon: 'arrow-up', color: 'var(--success-text)', word: 'Helps' },
  down: { icon: 'arrow-down', color: 'var(--charcoal)', word: 'Lowers' },
  flat: { icon: 'arrow-flat', color: 'var(--steel)', word: 'Neutral' },
} as const

/** "Why Runway says …" (DESIGN 03): arrow chip, sentence, source link that opens the source drawer. */
export function WhyList({ label, rows, note, onSource }: { label: string; rows: WhyRow[]; note?: string | null; onSource: (id: string) => void }) {
  return (
    <section aria-labelledby="h-why" className="glass" style={{ padding: '24px 16px 16px', display: 'flex', flexDirection: 'column', gap: 4 }}>
      <div style={{ padding: '0 8px 6px' }}>
        <h2 id="h-why" className="h2">Why Runway says “{label}”</h2>
        <p className="meta" style={{ margin: '2px 0 0' }}>Each line links to where it came from. An up arrow raises the confidence score, a down arrow lowers it.</p>
      </div>
      <ul style={{ margin: 0, padding: 0, listStyle: 'none' }}>
        {rows.map((w) => {
          const d = DIR[w.dir]
          return (
            <li key={w.text} className="row" style={{ display: 'grid', gridTemplateColumns: '28px minmax(0,1fr) auto', gap: 12, alignItems: 'start', padding: '12px 8px' }}>
              <span style={{ width: 28, height: 28, borderRadius: '50%', background: 'rgba(10,19,23,.05)', color: d.color, display: 'inline-flex', alignItems: 'center', justifyContent: 'center' }}>
                <Icon name={d.icon} size={16} />
              </span>
              <span style={{ fontSize: 15, color: 'var(--ink)', paddingTop: 3 }}>
                <span className="sr-only">{d.word}: </span>
                {w.text}
              </span>
              <button
                type="button"
                className="srclink"
                onClick={() => onSource(w.source.id)}
                aria-label={`${w.source.label}: open the source`}
              >
                {w.source.label}
              </button>
            </li>
          )
        })}
      </ul>
      {note && (
        <p style={{ margin: 8, padding: '14px 16px', borderRadius: 14, background: 'rgba(0,100,224,.07)', fontSize: 14, color: 'var(--ink)' }}>{note}</p>
      )}
    </section>
  )
}
