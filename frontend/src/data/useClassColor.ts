import { useCallback } from 'react'
import { CLASS_COLOR } from './demo'
import { useClasses } from './useHome'

/**
 * The colour of a class dot, bar or tile: `var(--class-…)` from the course's stored colour token
 * (`ClassSummary.color`, from `/api/classes`), so a real Canvas course keyed "CS540" or "PSYCH" gets its
 * own colour. Falls back to the five demo keys, then to stone while the class list loads.
 */
export function useClassColor(): (key: string) => string {
  const { data } = useClasses()
  return useCallback(
    (key: string) => {
      const token = data?.classes.find((c) => c.key === key)?.color
      return token ? `var(--${token})` : (CLASS_COLOR[key] ?? 'var(--stone)')
    },
    [data],
  )
}
