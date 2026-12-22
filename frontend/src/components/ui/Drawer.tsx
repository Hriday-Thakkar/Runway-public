import * as Dialog from '@radix-ui/react-dialog'
import { useRef, type ReactNode } from 'react'
import { Icon } from '@/components/icons/Icon'

/**
 * Side drawer (extends the Modal pattern, DESIGN §3.22): a glass card pinned to the right edge,
 * 440px wide, over the same rgba(10,19,23,0.25) scrim. Radix Dialog gives the focus trap, Esc and
 * focus return to the trigger. Used for sources ("See full announcement", "Read it").
 */
export function Drawer({
  open,
  onOpenChange,
  title,
  children,
}: {
  open: boolean
  onOpenChange: (o: boolean) => void
  title: string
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
          aria-describedby={undefined}
          style={{
            position: 'fixed',
            top: 16,
            right: 16,
            bottom: 16,
            width: 'min(440px, calc(100vw - 32px))',
            padding: 28,
            display: 'flex',
            flexDirection: 'column',
            gap: 16,
            overflowY: 'auto',
            background: 'rgba(255,255,255,.92)',
          }}
        >
          <div style={{ display: 'flex', alignItems: 'flex-start', gap: 12 }}>
            <Dialog.Title className="h2" style={{ flex: 1, minWidth: 0, overflowWrap: 'anywhere' }}>
              {title}
            </Dialog.Title>
            <Dialog.Close className="iconbtn" aria-label="Close">
              <Icon name="close" />
            </Dialog.Close>
          </div>
          {children}
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  )
}
