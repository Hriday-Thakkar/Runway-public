import { describe, expect, it } from 'vitest'
import {
  CanvasError,
  MAX_PAGES,
  RateLimited,
  SignedOut,
  buildUrl,
  createCanvasClient,
  nextLink,
  stripWhileOne,
} from '../src/canvas/http.ts'
import { CANVAS_HOST, fakeFetch } from './fakeCanvas.ts'

describe('Canvas HTTP client', () => {
  it('strips the while(1); prefix before parsing', async () => {
    expect(stripWhileOne('while(1);{"a":1}')).toBe('{"a":1}')
    const { fetch } = fakeFetch({ '/api/v1/x': { body: { ok: true } } })
    expect(await createCanvasClient(CANVAS_HOST, fetch).get('/api/v1/x')).toEqual({ ok: true })
  })

  it('also parses a body without the prefix', async () => {
    const { fetch } = fakeFetch({ '/api/v1/x': { raw: '{"ok":1}' } })
    expect(await createCanvasClient(CANVAS_HOST, fetch).get('/api/v1/x')).toEqual({ ok: 1 })
  })

  it('sends only GET, with the browser session and no other credential', async () => {
    const { fetch, requests } = fakeFetch({ '/api/v1/x': { body: [] } })
    const client = createCanvasClient(CANVAS_HOST, fetch)
    await client.get('/api/v1/x')
    await client.getAll('/api/v1/x')
    for (const r of requests) {
      expect(r.method).toBe('GET')
      expect(r.credentials).toBe('include')
      expect(Object.keys(r.headers).map((h) => h.toLowerCase())).toEqual(['accept'])
      expect(r.body).toBeNull()
    }
  })

  it('never leaves the Canvas host, even when a Link header points elsewhere', async () => {
    expect(() => buildUrl(CANVAS_HOST, 'https://evil.example.com/api/v1/x')).toThrow(CanvasError)
    expect(() => buildUrl(CANVAS_HOST, 'http://canvas.example.edu/api/v1/x')).toThrow(CanvasError)
    const { fetch, requests } = fakeFetch({
      '/api/v1/x': { body: [1], headers: { Link: '<https://evil.example.com/next>; rel="next"' } },
    })
    await expect(createCanvasClient(CANVAS_HOST, fetch).getAll('/api/v1/x')).rejects.toThrow(/off_host/)
    expect(requests.every((r) => new URL(r.url).host === CANVAS_HOST)).toBe(true)
  })

  it('refuses a host that is not a host name', () => {
    expect(() => createCanvasClient('canvas.example.edu/evil', fakeFetch({}).fetch)).toThrow(CanvasError)
    expect(() => createCanvasClient('localhost', fakeFetch({}).fetch)).toThrow(CanvasError)
  })

  it('follows rel="next" until there is none', async () => {
    const { fetch, requests } = fakeFetch({
      '/api/v1/x': (url) =>
        url.searchParams.get('page') === '2'
          ? { body: [3], headers: { Link: `<${url}>; rel="current"` } }
          : { body: [1, 2], headers: { Link: `<https://${CANVAS_HOST}/api/v1/x?page=2&per_page=100>; rel="next"` } },
    })
    expect(await createCanvasClient(CANVAS_HOST, fetch).getAll('/api/v1/x')).toEqual([1, 2, 3])
    expect(requests).toHaveLength(2)
  })

  it('without a Link header, asks for the next page until one comes back short', async () => {
    const full = Array.from({ length: 100 }, (_, i) => i)
    const { fetch, requests } = fakeFetch({
      '/api/v1/x': (url) => ({ body: url.searchParams.get('page') === '2' ? [100, 101] : full }),
    })
    const items = await createCanvasClient(CANVAS_HOST, fetch).getAll('/api/v1/x')
    expect(items).toHaveLength(102)
    expect(requests.map((r) => new URL(r.url).searchParams.get('page'))).toEqual([null, '2'])
  })

  it('stops after MAX_PAGES even if Canvas keeps saying next', async () => {
    const { fetch, requests } = fakeFetch({
      '/api/v1/x': (url) => ({ body: [1], headers: { Link: `<${url}>; rel="next"` } }),
    })
    await createCanvasClient(CANVAS_HOST, fetch).getAll('/api/v1/x')
    expect(requests).toHaveLength(MAX_PAGES)
  })

  it('reads the next link out of a full Link header', () => {
    expect(nextLink('<https://a/x?page=1>; rel="current",<https://a/x?page=2>; rel="next",<https://a/x?page=9>; rel="last"')).toBe('https://a/x?page=2')
    expect(nextLink(null)).toBeNull()
    expect(nextLink('<https://a/x>; rel="last"')).toBeNull()
  })

  it('stops all requests once X-Rate-Limit-Remaining drops below the floor', async () => {
    const { fetch, requests } = fakeFetch({ '/api/v1/x': { body: {}, headers: { 'X-Rate-Limit-Remaining': '42.5' } } })
    const client = createCanvasClient(CANVAS_HOST, fetch)
    await client.get('/api/v1/x') // this one is answered
    await expect(client.get('/api/v1/x')).rejects.toBeInstanceOf(RateLimited)
    expect(requests).toHaveLength(1)
  })

  it('treats a 403 "Rate Limit Exceeded" as rate limiting', async () => {
    const { fetch } = fakeFetch({ '/api/v1/x': { status: 403, raw: '403 Forbidden (Rate Limit Exceeded)' } })
    await expect(createCanvasClient(CANVAS_HOST, fetch).get('/api/v1/x')).rejects.toBeInstanceOf(RateLimited)
  })

  it('a signed-out session is SignedOut; a permission 401 is an ordinary failure', async () => {
    const { fetch } = fakeFetch({
      '/api/v1/out': { status: 401, body: { status: 'unauthenticated', errors: [{ message: 'user authorization required' }] } },
      '/api/v1/denied': { status: 401, body: { status: 'unauthorized' } },
      '/api/v1/redirect': { status: 302, raw: '' },
    })
    const client = createCanvasClient(CANVAS_HOST, fetch)
    await expect(client.get('/api/v1/out')).rejects.toBeInstanceOf(SignedOut)
    await expect(client.get('/api/v1/redirect')).rejects.toBeInstanceOf(SignedOut)
    const denied = await client.get('/api/v1/denied').catch((e: unknown) => e)
    expect(denied).toBeInstanceOf(CanvasError)
    expect(denied).not.toBeInstanceOf(SignedOut)
    expect((denied as CanvasError).status).toBe(401)
  })

  it('an HTML answer (a login page) is not JSON', async () => {
    const { fetch } = fakeFetch({ '/api/v1/x': { raw: '<!doctype html><title>Log in</title>' } })
    await expect(createCanvasClient(CANVAS_HOST, fetch).get('/api/v1/x')).rejects.toThrow(/not_json/)
  })

  it('a network failure is a CanvasError, never a crash', async () => {
    const client = createCanvasClient(CANVAS_HOST, async () => {
      throw new TypeError('Failed to fetch')
    })
    await expect(client.get('/api/v1/x')).rejects.toThrow(/network/)
  })
  describe('a file download that Canvas redirects to its file storage', () => {
    const url = `https://${CANVAS_HOST}/files/9/download?download_frd=1&verifier=T`
    const ok = () => new Response(new Uint8Array([37, 80, 68, 70]), { status: 200 })

    it('tries again without cookies when the first try is refused as a network error', async () => {
      const seen: Array<RequestCredentials | undefined> = []
      const fetch = async (_u: string, init: RequestInit) => {
        seen.push(init.credentials)
        if (init.credentials === 'include') throw new TypeError('Failed to fetch')
        return ok()
      }
      const bytes = await createCanvasClient(CANVAS_HOST, fetch).getBytes(url, 1000)
      expect(Array.from(bytes)).toEqual([37, 80, 68, 70])
      expect(seen).toEqual(['include', 'omit'])
    })

    it('does not try again after an answer, only after a network error', async () => {
      const seen: Array<RequestCredentials | undefined> = []
      const fetch = async (_u: string, init: RequestInit) => {
        seen.push(init.credentials)
        return new Response('', { status: 403 })
      }
      await expect(createCanvasClient(CANVAS_HOST, fetch).getBytes(url, 1000)).rejects.toThrow(/blocked/)
      expect(seen).toEqual(['include'])
    })

    it('is a network error when both tries fail', async () => {
      const fetch = async () => {
        throw new TypeError('Failed to fetch')
      }
      await expect(createCanvasClient(CANVAS_HOST, fetch).getBytes(url, 1000)).rejects.toThrow(/network/)
    })
  })
})
