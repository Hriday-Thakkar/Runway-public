import type { ReactNode } from 'react'
import type { SupporterBrief } from '@/data/contract'

/** Inline data chip inside the brief (DESIGN §3.48): 24px pill, white 75%, hairline border, 13px/600. */
function Chip({ children }: { children: ReactNode }) {
  return (
    <span style={{ display: 'inline-flex', alignItems: 'center', height: 24, padding: '0 10px', borderRadius: 100, background: 'rgba(255,255,255,.75)', border: '1px solid rgba(10,19,23,.08)', fontSize: 13, fontWeight: 600, color: 'var(--ink-deep)', verticalAlign: 'middle' }}>
      {children}
    </span>
  )
}

/** "{0}" markers in the paragraph become the matching data chip. */
function withChips(paragraph: string, chips: string[]) {
  return paragraph.split(/(\{\d+\})/).map((part, i) => {
    const m = /^\{(\d+)\}$/.exec(part)
    return m && chips[Number(m[1])] !== undefined ? <Chip key={i}>{chips[Number(m[1])]}</Chip> : part
  })
}

/** "How you can help" feature card (DESIGN §6 08b). Without a brief (AI unavailable) it says so plainly. */
export function HelpCard({ brief, firstName }: { brief: SupporterBrief | null; firstName: string }) {
  return (
    <section aria-labelledby="h-help" className="glass" style={{ padding: 28, display: 'flex', flexDirection: 'column', gap: 14 }}>
      <span className="cap">HOW YOU CAN HELP</span>
      {brief ? (
        <>
          <h2 id="h-help" style={{ margin: 0, fontSize: 26, lineHeight: 1.25, fontWeight: 600, letterSpacing: '-.5px', color: 'var(--ink-deep)' }}>{brief.headline}</h2>
          <p style={{ margin: 0, fontSize: 16, color: 'var(--ink)', lineHeight: 1.75 }}>{withChips(brief.paragraph, brief.dataChips)}</p>
          <ul style={{ margin: 0, paddingLeft: 20, listStyle: 'disc', fontSize: 16, color: 'var(--ink)', display: 'flex', flexDirection: 'column', gap: 6 }}>
            {brief.suggestions.map((s) => <li key={s}>{s}</li>)}
          </ul>
          <span style={{ fontSize: 12, color: 'var(--steel)' }}>{brief.footnote}</span>
        </>
      ) : (
        <>
          <h2 id="h-help" style={{ margin: 0, fontSize: 26, lineHeight: 1.25, fontWeight: 600, letterSpacing: '-.5px', color: 'var(--ink-deep)' }}>What {firstName} shares</h2>
          <p style={{ margin: 0, fontSize: 16, color: 'var(--ink)' }}>Runway's written summary isn't available right now. The classes and busy weeks below are up to date.</p>
        </>
      )}
    </section>
  )
}
