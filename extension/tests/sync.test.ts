import { beforeEach, describe, expect, it } from 'vitest'
import { deviceName, normalizeCanvasHost, normalizeRunwayBase, RunwayError } from '../src/runway.ts'
import { EMPTY_STATUS, pairDevice, runSync, shouldSyncOnCanvasOpen, unpair, type Saved, type Store } from '../src/sync.ts'
import { CANVAS_HOST, RUNWAY_BASE, fakeFetch, type Route } from './fakeCanvas.ts'
import { canvasRoutes } from './fixtures/canvas.ts'

const NOW = new Date('2026-12-05T18:00:00Z')
const TOKEN = 'rwd_test_device_token'

function memoryStore(initial: Partial<Saved> = {}): Store & { saved: Saved } {
  const store = {
    saved: { runwayBase: null, canvasHost: null, deviceToken: null, status: EMPTY_STATUS, ...initial } as Saved,
    async get() {
      return structuredClone(store.saved)
    },
    async set(patch: Partial<Saved>) {
      store.saved = { ...store.saved, ...structuredClone(patch) }
    },
  }
  return store
}

function runwayRoutes(over: Record<string, Route> = {}): Record<string, Route> {
  return {
    '/api/extension/pair': { body: { deviceToken: TOKEN } },
    '/api/ingest/sync': { status: 202, body: { syncId: 'sy_7', status: 'queued' } },
    ...over,
  }
}

const paired = () => memoryStore({ runwayBase: RUNWAY_BASE, canvasHost: CANVAS_HOST, deviceToken: TOKEN, status: { ...EMPTY_STATUS, phase: 'idle' } })

describe('pairing', () => {
  it('stores the token from the pair call and sends only the code and a device name', async () => {
    const fake = fakeFetch({}, runwayRoutes())
    const store = memoryStore()
    const status = await pairDevice({ fetch: fake.fetch, store, now: () => NOW }, {
      code: ' abcd-efgh ', runwayBase: 'http://localhost:5173/', canvasHost: 'https://canvas.example.edu/courses', platform: 'MacIntel',
    })
    expect(status.phase).toBe('idle')
    expect(store.saved).toMatchObject({ runwayBase: RUNWAY_BASE, canvasHost: CANVAS_HOST, deviceToken: TOKEN })
    expect(fake.requests).toHaveLength(1)
    const [request] = fake.requests
    expect(request.method).toBe('POST')
    expect(request.credentials).toBe('omit')
    expect(JSON.parse(request.body as string)).toEqual({ code: 'abcd-efgh', deviceName: 'Chrome on Mac' })
  })

  it('shows Runway\'s own message when the code is refused', async () => {
    const fake = fakeFetch({}, runwayRoutes({
      '/api/extension/pair': { status: 400, body: { error: { code: 'invalid_pair_code', message: "That code didn't work. Get a new code in Runway and try again." } } },
    }))
    const store = memoryStore()
    const error = await pairDevice({ fetch: fake.fetch, store, now: () => NOW }, { code: 'NOPE', runwayBase: RUNWAY_BASE, canvasHost: CANVAS_HOST, platform: 'Win32' }).catch((e: unknown) => e)
    expect(error).toBeInstanceOf(RunwayError)
    expect((error as RunwayError).message).toBe("That code didn't work. Get a new code in Runway and try again.")
    expect(store.saved.deviceToken).toBeNull()
  })

  it('refuses plain http to anything but this computer, and odd Canvas addresses', () => {
    expect(normalizeRunwayBase('http://localhost:5173/connect')).toBe('http://localhost:5173')
    expect(normalizeRunwayBase('https://runway.example.edu')).toBe('https://runway.example.edu')
    expect(normalizeRunwayBase('http://runway.example.edu')).toBeNull()
    // Built at run time so no credential-shaped URL sits in the repo (secret detection).
    const withLogin = ['https://', 'someone', ':', 'not-a-real-pw', '@', 'runway.example.edu'].join('')
    expect(normalizeRunwayBase(withLogin)).toBeNull()
    expect(normalizeRunwayBase('javascript:alert(1)')).toBeNull()
    expect(normalizeCanvasHost('Canvas.Example.edu')).toBe('canvas.example.edu')
    expect(normalizeCanvasHost('https://canvas.example.edu/courses/1')).toBe('canvas.example.edu')
    expect(normalizeCanvasHost('localhost')).toBeNull()
    expect(normalizeCanvasHost('not a host')).toBeNull()
  })

  it('names the device from the platform only', () => {
    expect(deviceName('MacIntel')).toBe('Chrome on Mac')
    expect(deviceName('Win32')).toBe('Chrome on Windows')
    expect(deviceName('Linux x86_64')).toBe('Chrome on Linux')
    expect(deviceName('')).toBe('Chrome on this computer')
  })
})

describe('a sync', () => {
  let store: ReturnType<typeof paired>
  beforeEach(() => {
    store = paired()
  })

  it('reads Canvas, then posts JSON to Runway with the device token and no cookie', async () => {
    const fake = fakeFetch(canvasRoutes(), runwayRoutes())
    const status = await runSync({ fetch: fake.fetch, store, now: () => NOW })
    expect(status).toMatchObject({ phase: 'idle', lastSyncId: 'sy_7', lastSyncAt: NOW.toISOString() })
    expect(status.summary?.courses).toBe(2)

    const toRunway = fake.requests.filter((r) => r.url.startsWith(RUNWAY_BASE) && r.method === 'POST')
    expect(toRunway).toHaveLength(1)
    const [post] = toRunway
    expect(post.url).toBe(`${RUNWAY_BASE}/api/ingest/sync`)
    expect(post.method).toBe('POST')
    expect(post.credentials).toBe('omit')
    expect(post.headers.Authorization).toBe(`Bearer ${TOKEN}`)
    expect(Object.keys(post.headers).map((h) => h.toLowerCase())).not.toContain('cookie')
    const body = JSON.parse(post.body as string)
    expect(body.canvasHost).toBe(CANVAS_HOST)
    expect(body.courses).toHaveLength(2)

    // The device token goes only to Runway, never to Canvas.
    for (const r of fake.requests.filter((q) => !q.url.startsWith(RUNWAY_BASE))) {
      expect(JSON.stringify(r)).not.toContain(TOKEN)
    }
  })

  it('signed out of Canvas: says so and sends nothing', async () => {
    const routes = canvasRoutes()
    routes['/api/v1/courses'] = { status: 401, body: { status: 'unauthenticated' } }
    const fake = fakeFetch(routes, runwayRoutes())
    const status = await runSync({ fetch: fake.fetch, store, now: () => NOW })
    expect(status.phase).toBe('signed_out')
    expect(status.message).toBe(`Log into ${CANVAS_HOST} so Runway can read your classes.`)
    expect(fake.requests.some((r) => r.url.startsWith(RUNWAY_BASE))).toBe(false)
  })

  it('a removed device (401 from Runway) forgets its token', async () => {
    const fake = fakeFetch(canvasRoutes(), runwayRoutes({ '/api/ingest/sync': { status: 401, body: { error: { code: 'unauthenticated', message: 'x' } } } }))
    const status = await runSync({ fetch: fake.fetch, store, now: () => NOW })
    expect(status.phase).toBe('unpaired')
    expect(store.saved.deviceToken).toBeNull()
  })

  it('Runway refusing the payload keeps the pairing and says it will retry', async () => {
    const fake = fakeFetch(canvasRoutes(), runwayRoutes({ '/api/ingest/sync': { status: 400, body: { error: { code: 'validation_failed', message: 'x' } } } }))
    const status = await runSync({ fetch: fake.fetch, store, now: () => NOW })
    expect(status.phase).toBe('error')
    expect(store.saved.deviceToken).toBe(TOKEN)
  })

  it('two triggers at once run one crawl', async () => {
    const fake = fakeFetch(canvasRoutes(), runwayRoutes())
    const deps = { fetch: fake.fetch, store, now: () => NOW }
    const [a, b] = await Promise.all([runSync(deps), runSync(deps)])
    expect(a).toEqual(b)
    expect(fake.requests.filter((r) => r.url.endsWith('/api/ingest/sync'))).toHaveLength(1)
  })

  it('does nothing until paired', async () => {
    const fake = fakeFetch(canvasRoutes(), runwayRoutes())
    const status = await runSync({ fetch: fake.fetch, store: memoryStore(), now: () => NOW })
    expect(status.phase).toBe('unpaired')
    expect(fake.requests).toHaveLength(0)
  })

  it('without Chrome\'s permission for the Canvas site: reads nothing, sends nothing, asks for access', async () => {
    const fake = fakeFetch(canvasRoutes(), runwayRoutes())
    const asked: string[] = []
    const canRead = async (host: string) => { asked.push(host); return false }
    const status = await runSync({ fetch: fake.fetch, store, now: () => NOW, canRead })
    expect(asked).toEqual([CANVAS_HOST])
    expect(status).toMatchObject({ phase: 'needs_access', message: `Allow Runway to read ${CANVAS_HOST} so it can sync your classes.` })
    expect(fake.requests).toHaveLength(0)
    expect(store.saved.deviceToken).toBe(TOKEN) // still paired: granting access starts the sync
    expect(shouldSyncOnCanvasOpen(status, NOW)).toBe(false)

    const granted = await runSync({ fetch: fake.fetch, store, now: () => NOW, canRead: async () => true })
    expect(granted).toMatchObject({ phase: 'idle', lastSyncId: 'sy_7', message: null })
  })

  it('disconnecting forgets the token', async () => {
    await unpair(store)
    expect(store.saved.deviceToken).toBeNull()
    expect(store.saved.status.phase).toBe('unpaired')
  })
})

describe('syncing when Canvas opens', () => {
  const at = (minutesAgo: number) => new Date(NOW.getTime() - minutesAgo * 60_000).toISOString()
  it('at most every ten minutes; every minute after a signed-out try; never while syncing or unpaired', () => {
    const idle = { ...EMPTY_STATUS, phase: 'idle' as const }
    expect(shouldSyncOnCanvasOpen({ ...idle, lastAttemptAt: null }, NOW)).toBe(true)
    expect(shouldSyncOnCanvasOpen({ ...idle, lastAttemptAt: at(5) }, NOW)).toBe(false)
    expect(shouldSyncOnCanvasOpen({ ...idle, lastAttemptAt: at(11) }, NOW)).toBe(true)
    expect(shouldSyncOnCanvasOpen({ ...idle, phase: 'signed_out', lastAttemptAt: at(2) }, NOW)).toBe(true)
    expect(shouldSyncOnCanvasOpen({ ...idle, phase: 'syncing', lastAttemptAt: at(60) }, NOW)).toBe(false)
    expect(shouldSyncOnCanvasOpen({ ...EMPTY_STATUS }, NOW)).toBe(false)
  })
})
