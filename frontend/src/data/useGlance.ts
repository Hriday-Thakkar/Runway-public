import { keepPreviousData, useQuery } from '@tanstack/react-query'
import type { ClassKey, ClassLabel } from './contract'
import { fetchGlance, previewGlance } from './glance'

const RETRY = { retry: 1, retryDelay: 300 } as const

/**
 * Week at a glance. `week` undefined asks for the default week. With `overrides` the screen shows the
 * what-if preview (POST /api/plan/glance/preview); the real view stays cached for Reset.
 */
export function useGlance(week: string | undefined, overrides: Record<ClassKey, ClassLabel>) {
  const previewing = Object.keys(overrides).length > 0
  const base = useQuery({
    queryKey: ['plan', 'glance', week ?? 'default'],
    queryFn: () => fetchGlance(week),
    staleTime: Infinity,
    placeholderData: keepPreviousData,
    ...RETRY,
  })
  const weekStart = week ?? base.data?.weekStart
  const preview = useQuery({
    queryKey: ['plan', 'glance', 'preview', weekStart, overrides],
    queryFn: () => previewGlance(weekStart!, overrides),
    enabled: previewing && Boolean(weekStart),
    staleTime: Infinity,
    placeholderData: keepPreviousData,
    retry: false,
  })
  const data = previewing ? (preview.data ?? base.data) : base.data
  return {
    data,
    /** The real levels, before any what-if. */
    real: base.data,
    isLoading: base.isLoading,
    isError: base.isError && !base.data,
    previewFailed: previewing && preview.isError,
    refetch: base.refetch,
  }
}
