import { useCallback } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import type { DecisionCard } from './contract'
import { DEMO } from './mode'
import { useMe } from './useAuth'
import { fetchNotifications, markRead, postDecision, reopenQuestion, type DecisionVerb, type NotificationsData } from './notifications'

const KEY = ['notifications'] as const

/** Both Notifications tabs (contract 3.5). Home, the bell and Notifications all read this one query. */
export function useNotifications() {
  // Real mode: only a signed-in student has notifications (the bell provider also sits around /login).
  const role = useMe().data?.user.role
  const q = useQuery({ queryKey: KEY, queryFn: fetchNotifications, staleTime: Infinity, enabled: DEMO || role === 'student' })
  return { data: q.data, isLoading: q.isLoading, isError: q.isError, refetch: q.refetch }
}

/** One card by id from either tab. */
export function useCard(id: string | undefined): DecisionCard | undefined {
  const { data } = useNotifications()
  if (!data || !id) return undefined
  return [...data.needsYou.items, ...data.updates.items].find((c) => c.id === id)
}

/** Card actions. Each throws on failure so `useAction` can show the inline error; on success the query refreshes. */
export function useDecisions() {
  const qc = useQueryClient()
  const refresh = useCallback(() => qc.invalidateQueries({ queryKey: KEY }), [qc])
  const decide = useCallback(
    async (id: string, verb: DecisionVerb) => {
      await postDecision(id, verb)
      await refresh()
      // Real API: an undo, redo or answer can change the plan and Home; the demo keeps those fixed.
      if (!DEMO) await Promise.all(['plan', 'home', 'me'].map((k) => qc.invalidateQueries({ queryKey: [k] })))
    },
    [qc, refresh],
  )
  const reopen = useCallback(
    async (id: string) => {
      const card = await reopenQuestion(id)
      if (DEMO) return refresh()
      // Real API: nothing changes on the server until the new answer is sent, so a refetch would undo this.
      qc.setQueryData<NotificationsData>(KEY, (d) => {
        if (!d) return d
        const swap = (r: NotificationsData['needsYou']) => ({ ...r, items: r.items.map((c) => (c.id === id ? card : c)) })
        return { ...d, needsYou: swap(d.needsYou), updates: swap(d.updates), unresolvedIds: [...d.unresolvedIds, id] }
      })
    },
    [qc, refresh],
  )
  const read = useCallback(
    async (ids: string[]) => {
      if (!ids.length) return
      await markRead(ids)
      await refresh()
    },
    [refresh],
  )
  return { decide, reopen, read }
}

export type { NotificationsData }
