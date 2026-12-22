// A fake Canvas for tests: answers GETs from a route table with bodies shaped like Canvas's
// (including the `while(1);` prefix), records every request, and fails the test on anything that
// is not a GET to the Canvas host.

export interface FakeResponse {
  status?: number
  body?: unknown
  raw?: string // a body sent as is (no while(1); prefix)
  bytes?: Uint8Array // a file's bytes, sent as is
  headers?: Record<string, string>
}

/** A route answers by pathname; a function can look at the query (for paging). */
export type Route = FakeResponse | ((url: URL) => FakeResponse)

export interface RecordedRequest {
  url: string
  method: string
  credentials: RequestCredentials | undefined
  headers: Record<string, string>
  body: string | null
  bodyBytes: Uint8Array | null
}

export const CANVAS_HOST = 'canvas.example.edu'
export const RUNWAY_BASE = 'http://localhost:5173'

export function fakeFetch(routes: Record<string, Route>, runway: Record<string, Route> = {}) {
  const requests: RecordedRequest[] = []
  const fetchImpl = async (input: string, init: RequestInit): Promise<Response> => {
    const url = new URL(input)
    const headers = Object.fromEntries(Object.entries((init.headers ?? {}) as Record<string, string>))
    requests.push({
      url: input,
      method: init.method ?? 'GET',
      credentials: init.credentials,
      headers,
      body: typeof init.body === 'string' ? init.body : null,
      bodyBytes: init.body instanceof Uint8Array ? init.body : null,
    })
    let route: Route | undefined
    if (url.host === CANVAS_HOST) {
      if ((init.method ?? 'GET') !== 'GET') throw new Error(`non-GET to Canvas: ${init.method} ${input}`)
      route = routes[url.pathname]
    } else if (url.origin === RUNWAY_BASE) {
      route = runway[url.pathname]
    } else {
      throw new Error(`request to an unexpected host: ${input}`)
    }
    const answer: FakeResponse = route === undefined
      ? { status: 404, body: { errors: [{ message: 'The specified resource does not exist.' }] } }
      : typeof route === 'function' ? route(url) : route
    const text = answer.raw ?? (url.host === CANVAS_HOST ? `while(1);${JSON.stringify(answer.body ?? null)}` : JSON.stringify(answer.body ?? null))
    if (answer.bytes) {
      return new Response(answer.bytes as unknown as BodyInit, {
        status: answer.status ?? 200,
        headers: { 'Content-Type': 'application/octet-stream', ...answer.headers },
      })
    }
    return new Response(text, {
      status: answer.status ?? 200,
      headers: { 'Content-Type': 'application/json', ...answer.headers },
    })
  }
  return { fetch: fetchImpl, requests }
}
