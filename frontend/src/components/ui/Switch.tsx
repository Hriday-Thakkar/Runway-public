import * as RSwitch from '@radix-ui/react-switch'

/** Toggle (DESIGN §3.15): Radix Switch on `.tog` + `.knob`, `role="switch"` with `aria-checked`. */
export function Switch({ checked, onCheckedChange, label, describedBy, disabled }: {
  checked: boolean
  onCheckedChange: (v: boolean) => void
  /** Accessible name; the visible label sits next to it. */
  label: string
  describedBy?: string
  disabled?: boolean
}) {
  return (
    <RSwitch.Root className="tog" checked={checked} onCheckedChange={onCheckedChange} aria-label={label} aria-describedby={describedBy} disabled={disabled}>
      <RSwitch.Thumb className="knob" />
    </RSwitch.Root>
  )
}
