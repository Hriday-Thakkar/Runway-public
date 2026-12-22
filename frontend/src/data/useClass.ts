import { useQuery, useQueryClient } from '@tanstack/react-query'
import type { GoalLetter } from './contract'
import { fetchClass, fetchSource, putConfidence, putGoal, putSyllabus } from './classes'

// One quick retry, then the screen shows its own error line (no long silent backoff).
const RETRY = { retry: 1, retryDelay: 300 }

export function useClass(key: string) {
  return useQuery({ queryKey: ['class', key.toUpperCase()], queryFn: () => fetchClass(key), ...RETRY })
}

export function useSource(id: string | null) {
  return useQuery({ queryKey: ['source', id], queryFn: () => fetchSource(id!), enabled: id !== null, ...RETRY })
}

/** Saves the student's confidence and refreshes the class (label and blend change). */
export function useSetConfidence(key: string) {
  const qc = useQueryClient()
  return async (value: number, runway: number) => {
    const res = await putConfidence(key, value, runway)
    await qc.invalidateQueries({ queryKey: ['class', key.toUpperCase()] })
    return res
  }
}

/** Saves the student's goal letter; the class, Home, the class list and the plan are read again (confidence and prep follow the goal). */
export function useSetGoal(key: string) {
  const qc = useQueryClient()
  return async (letter: GoalLetter) => {
    const res = await putGoal(key, letter)
    await Promise.all([
      qc.invalidateQueries({ queryKey: ['class', key.toUpperCase()] }),
      qc.invalidateQueries({ queryKey: ['classes'] }),
      qc.invalidateQueries({ queryKey: ['home'] }),
      qc.invalidateQueries({ queryKey: ['plan'] }),
    ])
    return res
  }
}

/** Sends a pasted syllabus; the read happens after the answer, so the class is refreshed on `refresh()`. */
export function useSetSyllabus(key: string) {
  const qc = useQueryClient()
  return {
    send: (text: string) => putSyllabus(key, text),
    refresh: () => qc.invalidateQueries({ queryKey: ['class', key.toUpperCase()] }),
  }
}
