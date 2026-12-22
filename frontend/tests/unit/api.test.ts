import { describe, expect, it } from 'vitest'
import { apiUrl } from '../../src/data/api.ts'

describe('apiUrl (same-origin API paths only)', () => {
  it('prefixes plain API paths', () => {
    expect(apiUrl('/auth/me')).toBe('/api/auth/me')
    expect(apiUrl('/plan?week=2026-11-30')).toBe('/api/plan?week=2026-11-30')
    expect(apiUrl('/plan/blocks/blk_3f2a/done')).toBe('/api/plan/blocks/blk_3f2a/done')
  })

  it.each([
    'https://evil.example/x',
    '//evil.example/x',
    'auth/me',
    '/../admin',
    '/auth/..',
    '/a//b',
    '/a\\b',
    '/a@evil.example',
    '/auth/me#x',
    '',
  ])('refuses %j', (path) => {
    expect(() => apiUrl(path)).toThrow('Not an API path')
  })
})
