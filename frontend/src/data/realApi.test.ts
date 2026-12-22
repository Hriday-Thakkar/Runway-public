// S5: the data layer in real mode (VITE_DEMO unset, as here in Vitest). `fetch` is stubbed, so these
// check what goes over the wire and how answers and failures come back, without a server.
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { api, ApiFailure, onUnauthorized, seg, setCsrfToken } from './api'
import { makeQueryClient, shouldRetry } from './queryClient'
import { postDecision } from './notifications'
import { fetchHome } from './home'
import { syncLabel } from './useSession'
import { agoLabel, todayIn } from '@/lib/ago'

type Call = { url: string; method: string; headers: Record<string, string>; body?: string }
let calls: Call[] = []

function reply(status: number, body: unknown) {
  vi.stubGlobal('fetch', vi.fn(async (url: string, init: RequestInit) => {
    calls.push({ url, method: init.method ?? 'GET', headers: init.headers as Record<string, string>, body: init.body as string | undefined })
    return new Response(body === undefined ? null : JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })
  }))
}

beforeEach(() => {
  calls = []
  setCsrfToken('tok_123')
})
afterEach(() => {
  vi.unstubAllGlobals()
  onUnauthorized(null)
})

describe('api()', () => {
  it('sends the CSRF header on POST but not on GET, and same-origin cookies', async () => {
    reply(200, { ok: true })
    await api('/plan')
    await api('/plan/blocks/bl_1/skip', { method: 'POST' })
    expect(calls[0].headers['X-CSRF-Token']).toBeUndefined()
    expect(calls[1].headers['X-CSRF-Token']).toBe('tok_123')
    expect(calls.map((c) => c.url)).toEqual(['/api/plan', '/api/plan/blocks/bl_1/skip'])
  })

  it('turns the contract error shape into ApiFailure with code, message and fields', async () => {
    reply(400, { error: { code: 'validation_failed', message: 'Check the email.', fields: ['email'] } })
    const e = await api('/auth/register', { method: 'POST', body: {} }).catch((x: unknown) => x)
    expect(e).toBeInstanceOf(ApiFailure)
    expect(e).toMatchObject({ status: 400, code: 'validation_failed', message: 'Check the email.', fields: ['email'] })
  })

  it('reports a body without the error shape, or no answer at all, as network', async () => {
    reply(502, '<html>bad gateway</html>')
    await expect(api('/home')).rejects.toMatchObject({ status: 502, code: 'network' })
    vi.stubGlobal('fetch', vi.fn(async () => { throw new TypeError('offline') }))
    await expect(api('/home')).rejects.toMatchObject({ status: 0, code: 'network' })
  })

  it('a 401 on a signed-in call clears the cache and signs out locally; /auth/me does not', async () => {
    const qc = makeQueryClient()
    qc.setQueryData(['me'], { user: { id: 'u_1' } })
    qc.setQueryData(['home'], { today: '2026-12-06' })
    qc.setQueryData(['runway'], { kept: true })
    reply(401, { error: { code: 'not_signed_in', message: 'Sign in.' } })
    await expect(api('/auth/me')).rejects.toMatchObject({ status: 401 })
    expect(qc.getQueryData(['home'])).toBeDefined()
    await expect(api('/home')).rejects.toMatchObject({ status: 401 })
    expect(qc.getQueryData(['home'])).toBeUndefined()
    expect(qc.getQueryData(['me'])).toBeNull()
    expect(qc.getQueryData(['runway'])).toEqual({ kept: true })
  })

  it('retries network trouble once and never a 4xx', () => {
    expect(shouldRetry(0, new ApiFailure(0, 'network', ''))).toBe(true)
    expect(shouldRetry(1, new ApiFailure(0, 'network', ''))).toBe(false)
    expect(shouldRetry(0, new ApiFailure(404, 'not_found', ''))).toBe(false)
    expect(shouldRetry(0, new ApiFailure(401, 'not_signed_in', ''))).toBe(false)
  })

  it('seg() passes server ids and refuses anything that could change the path', () => {
    expect(seg('dc_15')).toBe('dc_15')
    for (const bad of ['../x', 'a/b', 'a?b', '', 'x'.repeat(65)]) expect(() => seg(bad)).toThrow(ApiFailure)
  })
})

describe('real endpoints', () => {
  it('Undo sends POST /api/decisions/dc_15/undo with no body and returns the card', async () => {
    reply(200, { card: { id: 'dc_15', state: 'undone' }, planVersion: 'v16' })
    const card = await postDecision('dc_15', 'undo')
    expect(calls).toHaveLength(1)
    expect(calls[0]).toMatchObject({ url: '/api/decisions/dc_15/undo', method: 'POST', body: undefined })
    expect(card).toMatchObject({ id: 'dc_15', state: 'undone' })
  })

  it('answers and revert-date send the contract bodies', async () => {
    reply(200, { card: { id: 'dc_2' }, planVersion: 'v16' })
    await postDecision('dc_2', 'answer-yes')
    await postDecision('dc_2', 'revert-date')
    expect(calls[0]).toMatchObject({ url: '/api/decisions/dc_2/answer', body: JSON.stringify({ answer: 'yes' }) })
    expect(calls[1]).toMatchObject({ url: '/api/decisions/dc_2/revert-date', body: JSON.stringify({ confirm: true }) })
  })

  it('Home reads GET /api/home', async () => {
    reply(200, { today: '2026-12-06' })
    await expect(fetchHome()).resolves.toEqual({ today: '2026-12-06' })
    expect(calls[0]).toMatchObject({ url: '/api/home', method: 'GET' })
  })
})

describe('session words', () => {
  const now = new Date('2026-12-06T18:00:00Z')
  it('says the sync state the way the nav shows it', () => {
    expect(syncLabel('synced', '2026-12-06T17:48:00Z', now)).toBe('Synced 12 min ago')
    expect(syncLabel('synced', null, now)).toBe('Synced')
    expect(syncLabel('syncing', null, now)).toBe('Syncing…')
    expect(syncLabel('canvas_session_expired', null, now)).toBe('Log into Canvas')
    expect(syncLabel('extension_missing', null, now)).toBe('Install the extension')
  })
  it('relative times and today in the student zone', () => {
    expect(agoLabel('2026-12-06T17:59:50Z', now)).toBe('just now')
    expect(agoLabel('2026-12-06T15:00:00Z', now)).toBe('3 h ago')
    expect(agoLabel('2026-12-05T18:00:00Z', now)).toBe('1 day ago')
    expect(todayIn('America/Chicago', new Date('2026-12-07T03:00:00Z'))).toBe('2026-12-06')
    expect(todayIn('Not/AZone', now)).toMatch(/^\d{4}-\d{2}-\d{2}$/)
  })
})
