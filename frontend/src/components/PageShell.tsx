import type { ReactNode } from 'react'
import { NavCapsule } from '@/components/NavCapsule'

/** Backdrop + content column (DESIGN §2). `maxWidth` for narrower pages. `gap` 32 on Home. `nav="setup"` on Connect. */
export function PageShell({ children, maxWidth = 1280, gap = 28, nav = 'main' }: { children: ReactNode; maxWidth?: number; gap?: number; nav?: 'main' | 'setup' }) {
  return (
    <div className="app">
      <div className="page" style={{ maxWidth, gap }}>
        <NavCapsule variant={nav} />
        <main style={{ display: 'contents' }}>{children}</main>
      </div>
    </div>
  )
}
