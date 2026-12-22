/** Stat card (DESIGN §6 09): caption, 30px figure, 13px meta. */
export function StatCard({ caption, figure, meta }: { caption: string; figure: string; meta: string }) {
  return (
    <div className="glass" style={{ padding: '20px 22px', display: 'flex', flexDirection: 'column', gap: 2 }}>
      <span className="cap">{caption}</span>
      <span className="num" style={{ fontSize: 30, fontWeight: 600, letterSpacing: '-.6px', color: 'var(--ink-deep)' }}>{figure}</span>
      <span className="sub" style={{ fontSize: 13 }}>{meta}</span>
    </div>
  )
}
