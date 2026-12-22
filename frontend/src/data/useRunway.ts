// Demo mode only: the parsed demo JSON (lazy-loaded, so it is not in the production bundle's main chunk).
import { useQuery } from '@tanstack/react-query'
import { fetchRunway, type Runway } from './demo'
import { DEMO } from './mode'

export function useRunway(): { data: Runway | undefined; isLoading: boolean } {
  const q = useQuery({ queryKey: ['runway'], queryFn: fetchRunway, staleTime: Infinity, enabled: DEMO })
  return { data: q.data, isLoading: q.isLoading }
}
