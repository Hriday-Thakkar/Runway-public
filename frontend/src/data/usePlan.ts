import { useCallback } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { fetchFreeSlots, fetchPlanTerm, fetchPlanVersions, fetchPlanWeek, markBlockDone, moveBlock, restoreVersion, skipBlock } from './plan'

const KEYS = { week: ['plan', 'week'], term: ['plan', 'term'], versions: ['plan', 'versions'], free: ['plan', 'free-slots'] } as const

/** GET /api/plan for this week, or for `week` (a Monday, `YYYY-MM-DD`) when given (contract `PlanWeek`). */
export function usePlanWeek(week?: string) {
  const q = useQuery({ queryKey: [...KEYS.week, week ?? 'current'], queryFn: () => fetchPlanWeek(week), staleTime: Infinity })
  return { data: q.data, isLoading: q.isLoading, isError: q.isError, refetch: q.refetch }
}

/** GET /api/plan/term, only fetched when the Term view is open. */
export function usePlanTerm(enabled: boolean) {
  const q = useQuery({ queryKey: KEYS.term, queryFn: fetchPlanTerm, staleTime: Infinity, enabled })
  return { data: q.data, isLoading: q.isLoading, isError: q.isError, refetch: q.refetch }
}

export function usePlanVersions() {
  const q = useQuery({ queryKey: KEYS.versions, queryFn: fetchPlanVersions, staleTime: Infinity })
  return { data: q.data, isLoading: q.isLoading }
}

/** GET /api/plan/free-slots for this week, or for `week` (a Monday) when given. */
export function useFreeSlots(enabled: boolean, week?: string) {
  const q = useQuery({ queryKey: [...KEYS.free, week ?? 'current'], queryFn: () => fetchFreeSlots(week), staleTime: Infinity, enabled })
  return { data: q.data, isLoading: q.isLoading }
}

/** Plan writes. Each throws on failure (for `useAction`); on success the plan queries refresh. */
export function usePlanActions() {
  const qc = useQueryClient()
  const refresh = useCallback(() => qc.invalidateQueries({ queryKey: ['plan'] }), [qc])
  const done = useCallback(async (id: string, value: boolean) => { await markBlockDone(id, value); await refresh() }, [refresh])
  const skip = useCallback(async (id: string) => { await skipBlock(id); await refresh() }, [refresh])
  const move = useCallback(async (id: string, startsAt: string) => { await moveBlock(id, startsAt); await refresh() }, [refresh])
  const restore = useCallback(async (v: string, basedOn: string) => { await restoreVersion(v, basedOn); await refresh() }, [refresh])
  return { done, skip, move, restore }
}
