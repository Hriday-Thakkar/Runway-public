import { forwardRef, useId, type InputHTMLAttributes, type ReactNode } from 'react'

type Props = InputHTMLAttributes<HTMLInputElement> & {
  label: string
  /** Shown under the field in `warn-text`; also sets `aria-invalid`. */
  error?: ReactNode
  /** Quiet help under the field ("At least 8 characters."). */
  hint?: string
}

/** Text input (DESIGN §3.16): visible 14px/700 label, 44px field, inline error under it. */
export const TextField = forwardRef<HTMLInputElement, Props>(function TextField({ label, error, hint, id, ...rest }, ref) {
  const auto = useId()
  const fieldId = id ?? auto
  // The hint is hidden while an error shows, so it is only referenced when it is on screen.
  const hintId = hint && !error ? `${fieldId}-hint` : undefined
  const errId = error ? `${fieldId}-err` : undefined
  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
      <label htmlFor={fieldId} style={{ fontSize: 14, fontWeight: 700, color: 'var(--ink-deep)' }}>{label}</label>
      <input
        ref={ref}
        id={fieldId}
        className="input"
        aria-invalid={error ? true : undefined}
        aria-describedby={[errId, hintId].filter(Boolean).join(' ') || undefined}
        {...rest}
      />
      {error && <span id={errId} style={{ fontSize: 14, color: 'var(--warn-text)' }}>{error}</span>}
      {hintId && <span id={hintId} style={{ fontSize: 13, color: 'var(--steel)' }}>{hint}</span>}
    </div>
  )
})
