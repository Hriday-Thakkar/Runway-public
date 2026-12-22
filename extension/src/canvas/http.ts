// The only way the extension talks to Canvas. Rules (docs/canvas-ingest-spec.md section 2):
// - GET only, and only to the student's Canvas host. Anything else throws before a request leaves.
// - The browser's own Canvas session is used (`credentials: "include"`); nothing here reads,
//   stores or forwards a cookie or a token.
// - Every Canvas JSON body starts with `while(1);`; it is stripped before parsing.
// - Lists are paged: follow the `Link` header's `next`, or, without one, ask for the next `page`
//   until a page comes back short.
// - `X-Rate-Limit-Remaining` below the floor stops all further requests for this sync.

export type FetchLike = (input: string, init: RequestInit) => Promise<Response>

export const PER_PAGE = 100
export const MAX_PAGES = 50
export const RATE_LIMIT_FLOOR = 100

/** A read that failed. `status` is the HTTP status, `reason` a short code (never Canvas text). */
export class CanvasError extends Error {
  readonly status: number | null
  readonly reason: string
  constructor(status: number | null, reason: string) {
    super(`canvas ${status ?? '-'} ${reason}`)
    this.status = status
    this.reason = reason
  }
}

/** The browser is not signed in to Canvas (or the session expired). Stops the whole sync. */
export class SignedOut extends CanvasError {
  constructor(status: number | null) {
    super(status, 'signed_out')
  }
}

/** Canvas asked us to slow down. Stops the rest of this sync; what was read is still sent. */
export class RateLimited extends CanvasError {
  constructor(status: number | null) {
    super(status, 'rate_limited')
  }
}

export interface CanvasClient {
  readonly host: string
  /** One GET. `path` starts with `/` (or is a full URL on the Canvas host, as in a `Link`). */
  get(path: string, params?: Params): Promise<unknown>
  /** Every page of a list. */
  getAll(path: string, params?: Params): Promise<unknown[]>
  /**
   * The bytes of one file at a URL on the Canvas host (a file's download `url`). One GET that
   * follows Canvas's redirect to its file storage; nothing is sent but the browser's own session.
   * Throws `too_large` past `maxBytes` and `blocked` for a 401 or 403 (a locked file is not a lost
   * session).
   */
  getBytes(url: string, maxBytes: number): Promise<Uint8Array>
  /** Requests made so far (for the sync summary). */
  readonly requests: number
}

export type Params = Record<string, string | number | boolean | Array<string | number>>

const HOST_RE = /^[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?(?:\.[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?)+$/

export function isCanvasHost(host: string): boolean {
  return HOST_RE.test(host)
}

export function stripWhileOne(text: string): string {
  return text.replace(/^\s*while\(1\);/, '')
}

/** The `next` URL from a `Link` header, or null. */
export function nextLink(header: string | null): string | null {
  if (!header) return null
  for (const part of header.split(',')) {
    const match = part.match(/<([^>]+)>\s*;\s*rel="?next"?/)
    if (match) return match[1]
  }
  return null
}

export function buildUrl(host: string, path: string, params: Params = {}): string {
  const url = path.startsWith('https://') ? new URL(path) : new URL(`https://${host}${path}`)
  if (url.host !== host || url.protocol !== 'https:') throw new CanvasError(null, 'off_host')
  for (const [key, value] of Object.entries(params)) {
    if (Array.isArray(value)) for (const v of value) url.searchParams.append(key, String(v))
    else url.searchParams.set(key, String(value))
  }
  return url.toString()
}

export function createCanvasClient(host: string, fetchImpl: FetchLike): CanvasClient {
  if (!isCanvasHost(host)) throw new CanvasError(null, 'bad_host')
  let requests = 0
  let exhausted = false

  async function request(url: string): Promise<{ data: unknown; link: string | null }> {
    if (exhausted) throw new RateLimited(null)
    if (new URL(url).host !== host) throw new CanvasError(null, 'off_host')
    requests += 1
    let response: Response
    try {
      response = await fetchImpl(url, {
        method: 'GET',
        credentials: 'include',
        headers: { Accept: 'application/json' },
        redirect: 'manual',
        cache: 'no-store',
      })
    } catch {
      throw new CanvasError(null, 'network')
    }
    // A redirect from the API means the session is gone (Canvas sends you to its login page).
    if (response.type === 'opaqueredirect' || (response.status >= 300 && response.status < 400)) {
      throw new SignedOut(response.status || null)
    }
    const remaining = Number.parseFloat(response.headers.get('X-Rate-Limit-Remaining') ?? '')
    if (Number.isFinite(remaining) && remaining < RATE_LIMIT_FLOOR) exhausted = true

    const text = await response.text()
    let data: unknown = null
    let parsed = true
    try {
      data = JSON.parse(stripWhileOne(text))
    } catch {
      parsed = false
    }
    if (!response.ok) {
      const status = (data as { status?: unknown } | null)?.status
      if (response.status === 401 && status === 'unauthenticated') throw new SignedOut(401)
      if (response.status === 403 && /rate limit/i.test(text.slice(0, 200))) {
        exhausted = true
        throw new RateLimited(403)
      }
      throw new CanvasError(response.status, response.status === 404 ? 'not_found' : 'http_error')
    }
    if (!parsed) throw new CanvasError(response.status, 'not_json')
    return { data, link: response.headers.get('Link') }
  }

  return {
    host,
    get requests() {
      return requests
    },
    async get(path, params = {}) {
      return (await request(buildUrl(host, path, params))).data
    },
    async getBytes(url, maxBytes) {
      if (exhausted) throw new RateLimited(null)
      const target = buildUrl(host, url) // off the Canvas host (or not https) throws before a request
      requests += 1
      const attempt = (credentials: RequestCredentials) =>
        fetchImpl(target, {
          method: 'GET',
          credentials,
          headers: { Accept: '*/*' },
          redirect: 'follow',
          cache: 'no-store',
        })
      let response: Response
      try {
        response = await attempt('include')
      } catch {
        // Canvas redirects a download to its file storage on another host. If that host answers
        // with a wildcard CORS header, a request carrying cookies is refused by the browser as a
        // network error. The link carries its own one-time token, so one try without cookies is
        // enough (and sends less).
        try {
          response = await attempt('omit')
        } catch {
          throw new CanvasError(null, 'network')
        }
      }
      if (response.status === 401 || response.status === 403) throw new CanvasError(response.status, 'blocked')
      if (!response.ok) throw new CanvasError(response.status, response.status === 404 ? 'not_found' : 'http_error')
      const declared = Number.parseInt(response.headers.get('Content-Length') ?? '', 10)
      if (Number.isFinite(declared) && declared > maxBytes) throw new CanvasError(200, 'too_large')
      const bytes = new Uint8Array(await response.arrayBuffer())
      if (bytes.length > maxBytes) throw new CanvasError(200, 'too_large')
      return bytes
    },
    async getAll(path, params = {}) {
      const items: unknown[] = []
      let url: string | null = buildUrl(host, path, { per_page: PER_PAGE, ...params })
      let page = 1
      for (let n = 0; url !== null && n < MAX_PAGES; n += 1) {
        const { data, link } = await request(url)
        if (!Array.isArray(data)) throw new CanvasError(200, 'not_a_list')
        items.push(...data)
        const next = nextLink(link)
        if (next !== null) {
          url = buildUrl(host, next)
        } else if (link === null && data.length >= PER_PAGE) {
          page += 1
          url = buildUrl(host, path, { per_page: PER_PAGE, ...params, page })
        } else {
          url = null
        }
      }
      return items
    },
  }
}
