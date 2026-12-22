import { createContext, useContext, useMemo, type ReactNode } from 'react'
import { useNotifications } from '@/data/useNotifications'
import { useSession } from '@/data/useSession'

// Cross-screen client state. Decision-card state (applied, undone, reverted, answered) lives in the
// notifications query in `src/data/`, shared by Home, Notifications and the bell, so an Undo on one
// screen shows on the other. This provider exposes what the nav needs.

type AppState = {
  /** Unresolved items in Notifications > Needs you. Drives the bell badge. */
  needsYouCount: number
}

const Ctx = createContext<AppState | null>(null)

export function AppStateProvider({ children }: { children: ReactNode }) {
  const { data } = useNotifications()
  const session = useSession()
  // The notifications query follows Undo and answers at once; until it loads, real mode uses `me.needsYouCount`.
  const needsYouCount = data?.needsYou.counts.needsYou ?? session.needsYouCount ?? 0
  const value = useMemo<AppState>(() => ({ needsYouCount }), [needsYouCount])
  return <Ctx.Provider value={value}>{children}</Ctx.Provider>
}

export function useAppState(): AppState {
  const v = useContext(Ctx)
  if (!v) throw new Error('useAppState must be used inside AppStateProvider')
  return v
}
