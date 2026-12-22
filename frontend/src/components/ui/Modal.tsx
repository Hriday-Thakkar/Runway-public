import * as Dialog from '@radix-ui/react-dialog'
import { useRef, type ReactNode } from 'react'

/** Glass confirm modal, 480px, over rgba(10,19,23,0.25) (INTERACTIONS: Home). */
export function Modal({
  open,
  onOpenChange,
  title,
  description,
  children,
}: {
  open: boolean
  onOpenChange: (o: boolean) => void
  title: string
  description?: string
  children: ReactNode
}) {
  // Controlled dialogs have no Radix Trigger, so remember who opened it and give focus back on close.
  const opener = useRef<HTMLElement | null>(null)
  return (
    <Dialog.Root open={open} onOpenChange={onOpenChange}>
      <Dialog.Portal>
        <Dialog.Overlay style={{ position: 'fixed', inset: 0, background: 'rgba(10,19,23,0.25)' }} />
        <Dialog.Content
          onOpenAutoFocus={() => {
            opener.current = document.activeElement as HTMLElement | null
          }}
          onCloseAutoFocus={(e) => {
            const el = opener.current
            opener.current = null
            if (el && el.isConnected) {
              e.preventDefault()
              el.focus()
            }
          }}
          className="glass"
          style={{
            position: 'fixed',
            top: '50%',
            left: '50%',
            transform: 'translate(-50%,-50%)',
            width: 'min(480px, calc(100vw - 32px))',
            padding: 28,
            display: 'flex',
            flexDirection: 'column',
            gap: 16,
            background: 'rgba(255,255,255,.92)',
          }}
        >
          <Dialog.Title className="h2" style={{ fontSize: 22 }}>
            {title}
          </Dialog.Title>
          {description ? (
            <Dialog.Description className="meta" style={{ margin: 0 }}>
              {description}
            </Dialog.Description>
          ) : (
            <Dialog.Description className="sr-only" />
          )}
          {children}
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  )
}
