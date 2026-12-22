import type { ButtonHTMLAttributes, ReactNode } from 'react'
import { Link, type LinkProps } from 'react-router-dom'

type Variant = 'ink' | 'ghost' | 'link'

function cls(variant: Variant, sm?: boolean, destructive?: boolean, extra?: string) {
  const v = variant === 'ink' ? 'p-ink' : variant === 'ghost' ? 'p-ghost' : 'p-link'
  return ['pill', v, sm ? 'sm' : '', destructive ? 'destructive' : '', extra ?? ''].filter(Boolean).join(' ')
}

type BtnProps = ButtonHTMLAttributes<HTMLButtonElement> & {
  variant?: Variant
  sm?: boolean
  destructive?: boolean
  /** Locks the button and shows the "-ing" label (INTERACTIONS: global). */
  busy?: boolean
  busyLabel?: string
  children: ReactNode
}

export function Button({ variant = 'ghost', sm, destructive, busy, busyLabel, children, className, disabled, ...rest }: BtnProps) {
  return (
    <button
      type="button"
      {...rest}
      className={cls(variant, sm, destructive, className)}
      disabled={disabled || busy}
      aria-busy={busy || undefined}
      aria-disabled={disabled || busy || undefined}
    >
      {busy && busyLabel ? busyLabel : children}
    </button>
  )
}

export function LinkButton({ variant = 'ghost', sm, className, children, ...rest }: LinkProps & { variant?: Variant; sm?: boolean }) {
  return (
    <Link {...rest} className={cls(variant, sm, false, className)}>
      {children}
    </Link>
  )
}
