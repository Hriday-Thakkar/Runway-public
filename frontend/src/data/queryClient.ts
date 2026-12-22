// The app's one QueryClient. A 401 from any signed-in call ends the session on this side too:
// cached data is dropped (another person may sign in next) and `me` becomes null, so RequireAuth
// sends the visitor to /login and back to the same page after signing in.
import { QueryClient } from '@tanstack/react-query'
import { ApiFailure, onUnauthorized, setCsrfToken } from './api'

/** No retries for answers that will not change on a retry (4xx); one retry for network trouble and 5xx. */
export function shouldRetry(count: number, error: unknown): boolean {
  if (error instanceof ApiFailure && error.status >= 400 && error.status < 500) return false
  return count < 1
}

export function signedOutLocally(qc: QueryClient) {
  setCsrfToken('')
  qc.removeQueries({ predicate: (q) => q.queryKey[0] !== 'runway' && q.queryKey[0] !== 'me' })
  qc.setQueryData(['me'], null)
}

export function makeQueryClient(): QueryClient {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: shouldRetry } } })
  onUnauthorized(() => signedOutLocally(qc))
  return qc
}
