import { describe, expect, it } from 'vitest'
import { BlockedRequest, guardedFetch, isAllowed } from '../src/guard.ts'
import { hasAny, SYLLABUS_WORDS } from '../src/canvas/modules.ts'

const allowed = { canvasHost: 'canvas.example.edu', runwayBase: 'http://localhost:5173' }

describe('the request guard (every fetch the extension makes goes through it)', () => {
  it('allows only the paired Canvas host over https and the Runway origin', () => {
    expect(isAllowed('https://canvas.example.edu/api/v1/courses?per_page=100', allowed)).toBe(true)
    expect(isAllowed('http://localhost:5173/api/ingest/sync', allowed)).toBe(true)

    expect(isAllowed('http://canvas.example.edu/api/v1/courses', allowed)).toBe(false) // plain http
    expect(isAllowed('https://canvas.example.edu.evil.test/api/v1/courses', allowed)).toBe(false)
    expect(isAllowed('https://evil.test/?u=https://canvas.example.edu/', allowed)).toBe(false)
    expect(isAllowed(['https://', 'user:pw', '@canvas.example.edu/'].join(''), allowed)).toBe(false)
    expect(isAllowed('http://localhost:8001/api/ingest/sync', allowed)).toBe(false) // another port
    expect(isAllowed('http://169.254.169.254/latest/meta-data', allowed)).toBe(false)
    expect(isAllowed('file:///etc/passwd', allowed)).toBe(false)
    expect(isAllowed('/api/v1/courses', allowed)).toBe(false) // not absolute
    expect(isAllowed('https://canvas.example.edu/', { canvasHost: null, runwayBase: null })).toBe(false)
  })

  it('refuses before the network is touched, and passes allowed calls through unchanged', async () => {
    const seen: string[] = []
    const fetch = guardedFetch(async (url) => {
      seen.push(url)
      return new Response('{}')
    }, async () => allowed)
    await expect(fetch('https://evil.test/x', { method: 'GET' })).rejects.toBeInstanceOf(BlockedRequest)
    expect(seen).toEqual([])
    await fetch('https://canvas.example.edu/api/v1/courses', { method: 'GET' })
    expect(seen).toEqual(['https://canvas.example.edu/api/v1/courses'])
  })

  it('reads the allowed addresses on every call (pairing changes them)', async () => {
    let now = { canvasHost: null as string | null, runwayBase: null as string | null }
    const fetch = guardedFetch(async () => new Response('{}'), async () => now)
    await expect(fetch('http://localhost:5173/api/extension/pair', { method: 'POST' })).rejects.toBeInstanceOf(BlockedRequest)
    now = allowed
    await expect(fetch('http://localhost:5173/api/extension/pair', { method: 'POST' })).resolves.toBeInstanceOf(Response)
  })
})

describe('keyword matching on titles (plain substrings, no regular expressions)', () => {
  it('matches like the old case-insensitive patterns', () => {
    expect(hasAny('Course Syllabus (Fall)', SYLLABUS_WORDS)).toBe(true)
    expect(hasAny('GRADING POLICIES', SYLLABUS_WORDS)).toBe(true)
    expect(hasAny('Week 3 reading', SYLLABUS_WORDS)).toBe(false)
  })

  it('stays fast on a long hostile title', () => {
    const title = `${'a'.repeat(200_000)}!`
    const start = Date.now()
    expect(hasAny(title, SYLLABUS_WORDS)).toBe(false)
    expect(Date.now() - start).toBeLessThan(200)
  })
})
