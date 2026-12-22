import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { decideHeld, fetchEvals, fetchHeld, fetchRuns, fetchStats, fetchTrace, fetchUsage } from './admin'

const opts = { retry: 1, retryDelay: 300 }

export const useAdminStats = () => useQuery({ queryKey: ['admin', 'stats'], queryFn: fetchStats, ...opts })
export const useRuns = () => useQuery({ queryKey: ['admin', 'runs'], queryFn: fetchRuns, ...opts })
export const useTrace = (id: string, on: boolean) => useQuery({ queryKey: ['admin', 'trace', id], queryFn: () => fetchTrace(id), enabled: on, ...opts })
export const useHeld = () => useQuery({ queryKey: ['admin', 'held'], queryFn: fetchHeld, ...opts })
export const useUsage = () => useQuery({ queryKey: ['admin', 'usage'], queryFn: fetchUsage, ...opts })
export const useEvals = () => useQuery({ queryKey: ['admin', 'evals'], queryFn: fetchEvals, ...opts })

/** Release or discard a held item; the held list and the stats count refresh. */
export function useDecideHeld() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: ({ id, action }: { id: string; action: 'release' | 'discard' }) => decideHeld(id, action),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ['admin', 'held'] })
      void qc.invalidateQueries({ queryKey: ['admin', 'stats'] })
    },
  })
}
