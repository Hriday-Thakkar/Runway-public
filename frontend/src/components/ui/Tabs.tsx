import * as RTabs from '@radix-ui/react-tabs'
import type { ReactNode } from 'react'

/**
 * Segmented control (DESIGN §3.3): a glass capsule of `.tab` triggers on Radix Tabs, so arrow keys,
 * roles and aria-selected come for free. Wrap the list and the panels in `TabsRoot`.
 */
export function TabsRoot({ value, onValueChange, children }: { value: string; onValueChange: (v: string) => void; children: ReactNode }) {
  return (
    <RTabs.Root value={value} onValueChange={onValueChange} style={{ display: 'contents' }}>
      {children}
    </RTabs.Root>
  )
}

export type SegmentItem = { value: string; label: string; badge?: ReactNode }

export function SegmentedList({ label, items }: { label: string; items: SegmentItem[] }) {
  return (
    <RTabs.List aria-label={label} className="glass" style={{ display: 'inline-flex', padding: 4, borderRadius: 100, gap: 2 }}>
      {items.map((it) => (
        <RTabs.Trigger key={it.value} value={it.value} className="tab">
          {it.label}{it.badge ? ' ' : null}
          {it.badge}
        </RTabs.Trigger>
      ))}
    </RTabs.List>
  )
}

export const TabPanel = ({ value, children }: { value: string; children: ReactNode }) => (
  <RTabs.Content value={value} style={{ display: 'flex', flexDirection: 'column', gap: 16, outline: 'none' }} tabIndex={-1}>
    {children}
  </RTabs.Content>
)

/** Count shown inside a tab: `warn` pill for things that need action, muted number otherwise. */
export function TabCount({ n, warn }: { n: number; warn?: boolean }) {
  if (warn) {
    if (n === 0) return null
    return (
      <span
        className="num"
        style={{
          minWidth: 20, height: 20, padding: '0 6px', boxSizing: 'border-box', borderRadius: 100, fontSize: 12,
          display: 'inline-flex', alignItems: 'center', justifyContent: 'center', background: 'var(--warn)', color: '#fff',
        }}
      >
        {n}
      </span>
    )
  }
  return (
    <span className="num" style={{ fontSize: 13, color: 'inherit', opacity: 0.7 }}>
      {n}
    </span>
  )
}

/**
 * Segmented toggle (DESIGN §3.3) for switching a view in place when there are no tab panels
 * (Plan's Week / Term): the same glass capsule, buttons with `aria-pressed`.
 */
export function SegmentedToggle({ label, value, onChange, items }: { label: string; value: string; onChange: (v: string) => void; items: { value: string; label: string }[] }) {
  return (
    <span role="group" aria-label={label} className="glass" style={{ display: 'inline-flex', padding: 4, borderRadius: 100, gap: 2 }}>
      {items.map((it) => (
        <button
          key={it.value}
          type="button"
          className="tab"
          aria-pressed={it.value === value}
          data-state={it.value === value ? 'active' : undefined}
          onClick={() => onChange(it.value)}
        >
          {it.label}
        </button>
      ))}
    </span>
  )
}
