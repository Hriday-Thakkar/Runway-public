// Who is signed in, what day it is for them and how their sync is doing, for the nav and every screen.
// Demo: the student, date and sync line of design/data/demo-data.json (App.tsx loads it first).
// Real: `GET /api/auth/me` (contract 3.1); "today" is the date in the student's own time zone.
import { useQuery } from '@tanstack/react-query'
import type { SyncState } from './contract'
import { DEMO } from './mode'
import { useMe } from './useAuth'
import { fetchRunway } from './demo'
import { agoLabel, todayIn } from '@/lib/ago'

export type Session = {
  name: string
  initials: string
  /** ISO date, "2026-11-30". */
  today: string
  sync: { state: SyncState; label: string }
  /** Real mode only: the bell count from `me`. Demo derives it from the notifications query. */
  needsYouCount: number | null
}

const EMPTY: Session = { name: '', initials: '', today: todayIn('UTC'), sync: { state: 'synced', label: '' }, needsYouCount: null }

export function syncLabel(state: SyncState, lastSyncAt: string | null, now = new Date()): string {
  if (state === 'syncing') return 'Syncing…'
  if (state === 'canvas_session_expired') return 'Log into Canvas'
  if (state === 'extension_missing') return 'Install the extension'
  return lastSyncAt ? `Synced ${agoLabel(lastSyncAt, now)}` : 'Synced'
}

export function useSession(): Session {
  const me = useMe().data
  const runway = useQuery({ queryKey: ['runway'], queryFn: fetchRunway, staleTime: Infinity, enabled: DEMO }).data
  if (DEMO) {
    if (!runway) return EMPTY
    const s = runway.student
    return { name: s.name, initials: s.initials, today: runway.today, sync: { state: 'synced', label: s.syncLabel }, needsYouCount: null }
  }
  if (!me) return EMPTY
  return {
    name: me.user.name,
    initials: me.user.initials,
    today: todayIn(me.user.timezone),
    sync: { state: me.sync.state, label: syncLabel(me.sync.state, me.sync.lastSyncAt) },
    needsYouCount: me.needsYouCount,
  }
}
