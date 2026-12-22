import { useCallback } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { createPairCode, fetchConnectStatus, fetchSyncProgress } from './connect'

const STATUS_KEY = ['connect', 'status'] as const

/**
 * Paired devices and the sync to follow. Polled every 2 s until a device is paired and its first sync has
 * started (with the real API the sync arrives a few seconds after the pairing).
 */
export function useConnectStatus() {
  const q = useQuery({
    queryKey: STATUS_KEY,
    queryFn: fetchConnectStatus,
    refetchInterval: (query) => (query.state.data?.devices.length && query.state.data.syncId ? false : 2000),
  })
  return { data: q.data, isLoading: q.isLoading, isError: q.isError, refetch: q.refetch }
}

/** GET /api/sync/{syncId}, polled every second until the sync is done (or failed). */
export function useSyncProgress(syncId: string | null) {
  const q = useQuery({
    queryKey: ['connect', 'sync', syncId],
    queryFn: () => fetchSyncProgress(syncId as string),
    enabled: syncId !== null,
    refetchInterval: (query) => (query.state.data?.done ? false : 1000),
    retry: false,
  })
  return { data: q.data, isLoading: q.isLoading, isError: q.isError, refetch: q.refetch }
}

/** POST /api/extension/pair-code. Throws on failure (for `useAction`); a new code refreshes the status. */
export function usePairCode() {
  const qc = useQueryClient()
  return useCallback(async () => {
    const code = await createPairCode()
    await qc.invalidateQueries({ queryKey: STATUS_KEY })
    return code
  }, [qc])
}
