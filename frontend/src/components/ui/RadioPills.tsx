import * as RRadio from '@radix-ui/react-radio-group'

/**
 * Radio pills (DESIGN §6 07): Radix RadioGroup, each option a `.pill.sm`; the chosen one is filled
 * `ink-deep`. Arrow keys move between options.
 */
export function RadioPills<T extends string>({ label, value, onChange, options }: {
  label: string
  value: T
  onChange: (v: T) => void
  options: { value: T; label: string }[]
}) {
  return (
    <RRadio.Root aria-label={label} value={value} onValueChange={(v) => onChange(v as T)} style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
      {options.map((o) => (
        <RRadio.Item key={o.value} value={o.value} className={`pill sm ${o.value === value ? 'p-ink' : 'p-ghost'}`}>
          {o.label}
        </RRadio.Item>
      ))}
    </RRadio.Root>
  )
}
