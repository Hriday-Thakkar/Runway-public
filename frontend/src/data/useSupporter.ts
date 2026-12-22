import { useMutation, useQuery } from '@tanstack/react-query'
import { fetchRoster, fetchSummary, sendNote } from './supporter'

const opts = { retry: 1, retryDelay: 300 }

export const useRoster = () => useQuery({ queryKey: ['supporter', 'roster'], queryFn: fetchRoster, ...opts })

export const useSummary = (id: string) =>
  useQuery({ queryKey: ['supporter', 'summary', id], queryFn: () => fetchSummary(id), ...opts, retry: (n, e) => n < 1 && !(e instanceof Error && 'status' in e && (e as { status: number }).status === 404) })

export const useSendNote = (id: string) => useMutation({ mutationFn: (text: string) => sendNote(id, { text }) })
