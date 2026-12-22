import { useEffect } from 'react'

/**
 * Toast (INTERACTIONS 07): ink tooltip style, bottom centre, gone after 4 s. The live region is always
 * in the page so screen readers hear each new message. `align="start"` (Settings) puts it bottom-left, in the
 * empty 220px column under the sub-nav, so it doesn't cover the content column (QA1).
 */
export function Toast({ message, onDone, ms = 4000, align = 'center' }: { message: string | null; onDone: () => void; ms?: number; align?: 'center' | 'start' }) {
  useEffect(() => {
    if (!message) return
    const t = setTimeout(onDone, ms)
    return () => clearTimeout(t)
  }, [message, onDone, ms])
  return (
    <div
      role="status"
      aria-live="polite"
      className="toast-host"
      style={{
        position: 'fixed', display: 'flex', pointerEvents: 'none', zIndex: 20,
        ...(align === 'start' ? { left: 'max(24px, calc((100vw - 1280px) / 2 + 40px))', justifyContent: 'flex-start' } : { left: 0, right: 0, justifyContent: 'center' }),
      }}
    >
      {message && (
        <span className="tooltip" style={{ maxWidth: align === 'start' ? 220 : 420, fontSize: 14, padding: '12px 16px' }}>
          {message}
        </span>
      )}
    </div>
  )
}
