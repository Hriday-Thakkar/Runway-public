// Fetch client for the real API (docs/api-contract.md section 1). Same origin through the Vite
// `/api` proxy, so the session cookie rides along; unsafe requests carry the CSRF header.

const UNSAFE = new Set(['POST', 'PUT', 'PATCH', 'DELETE'])
let csrfToken = ''

/** Set from `GET /api/auth/me`; cleared on sign-out. */
export function setCsrfToken(token: string) {
  csrfToken = token
}

/**
 * Every failed call throws this. `code` is the contract's error code, or `network` when the API
 * could not be reached or did not answer in the error shape. `message` is safe to show.
 */
export class ApiFailure extends Error {
  readonly status: number
  readonly code: string
  readonly fields: string[]
  constructor(status: number, code: string, message: string, fields: string[] = []) {
    super(message)
    this.status = status
    this.code = code
    this.fields = fields
  }
}

// Only plain paths under our own `/api`: no scheme, no host, no `//`, no `..`, no backslash.
// The paths come from our code ("/auth/login"), never from user input; this check makes sure a
// mistake can never turn the client into a fetch of some other origin (SAST finding, see
// docs/threat-model.md).
const API_PATH = /^\/[A-Za-z0-9_\-./]*(\?[A-Za-z0-9_\-.=&%]*)?$/

/** `/auth/me` -> `/api/auth/me`; throws for anything that is not a same-origin API path. */
export function apiUrl(path: string): string {
  if (!API_PATH.test(path) || path.includes('//') || path.includes('..')) throw new Error('Not an API path')
  return `/api${path}`
}

/** One path segment from an id the server gave us ("dc_15", "bl_3"); anything else throws. */
export function seg(id: string): string {
  if (!/^[A-Za-z0-9_-]{1,64}$/.test(id)) throw new ApiFailure(404, 'not_found', "We couldn't find that.")
  return id
}

// Called when a signed-in call comes back 401 (the session ended or expired). `queryClient.ts` sets it:
// it clears the cached data and marks the user signed out, so the guard sends every page to /login.
let unauthorized: (() => void) | null = null
const SIGN_IN_PATHS = new Set(['/auth/me', '/auth/login', '/auth/register', '/auth/logout'])

export function onUnauthorized(fn: (() => void) | null) {
  unauthorized = fn
}

/** True for a 404 in the contract's error shape (a missing item, not a broken connection). */
export const isNotFound = (e: unknown) => e instanceof ApiFailure && e.status === 404

export async function api<T>(path: string, init: { method?: string; body?: unknown } = {}): Promise<T> {
  const method = init.method ?? 'GET'
  const headers: Record<string, string> = { Accept: 'application/json' }
  if (init.body !== undefined) headers['Content-Type'] = 'application/json'
  if (UNSAFE.has(method) && csrfToken) headers['X-CSRF-Token'] = csrfToken
  // Serialised before the call: the request is built only from our own values (see threat-model).
  const url = apiUrl(path)
  const payload = init.body === undefined ? undefined : JSON.stringify(init.body)
  let res: Response
  try {
    res = await fetch(url, { method, headers, credentials: 'same-origin', body: payload })
  } catch {
    throw new ApiFailure(0, 'network', "Couldn't reach Runway.")
  }
  const json: unknown = await res.json().catch(() => null)
  if (!res.ok) {
    const err = (json as { error?: { code?: string; message?: string; fields?: string[] } } | null)?.error
    if (res.status === 401 && !SIGN_IN_PATHS.has(path.split('?')[0])) unauthorized?.()
    if (!err?.code) throw new ApiFailure(res.status, 'network', "Couldn't reach Runway.")
    throw new ApiFailure(res.status, err.code, err.message ?? '', err.fields ?? [])
  }
  return json as T
}
