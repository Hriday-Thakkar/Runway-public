import { useQuery } from '@tanstack/react-query'
import { fetchClasses, fetchHome } from './home'

const RETRY = { retry: 1, retryDelay: 300 }

/** GET /api/home (contract `Home`). Card state (undo, answers) comes from `useNotifications`, not from here. */
export function useHome() {
  return useQuery({ queryKey: ['home'], queryFn: fetchHome, ...RETRY })
}

/** GET /api/classes (contract `ClassesResponse`). */
export function useClasses() {
  return useQuery({ queryKey: ['classes'], queryFn: fetchClasses, ...RETRY })
}
