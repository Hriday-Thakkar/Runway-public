import { describe, expect, it } from 'vitest'
import { EMPTY_STATUS } from '../src/sync.ts'
import { relative, statusView } from '../src/view.ts'

const NOW = new Date('2026-12-05T18:00:00Z')
const summary = { courses: 5, skipped: 1, assignments: 40, announcements: 12, documents: 3, sourceErrors: 2, requests: 60, rateLimited: false }

describe('popup status', () => {
  it('relative times', () => {
    expect(relative('2026-12-05T17:59:40Z', NOW)).toBe('just now')
    expect(relative('2026-12-05T17:48:00Z', NOW)).toBe('12 min ago')
    expect(relative('2026-12-05T15:00:00Z', NOW)).toBe('3 h ago')
    expect(relative('2026-12-01T15:00:00Z', NOW)).toMatch(/^(Mon|Tue) Dec 1$/)
  })

  it('synced: a word and a number of classes', () => {
    const v = statusView({ ...EMPTY_STATUS, phase: 'idle', lastSyncAt: '2026-12-05T17:48:00Z', summary }, 'canvas.example.edu', NOW)
    expect(v).toMatchObject({ tone: 'success', badge: 'Synced', line: '12 min ago · 5 classes', syncing: false })
  })

  it('syncing disables Sync now', () => {
    const v = statusView({ ...EMPTY_STATUS, phase: 'syncing' }, 'canvas.example.edu', NOW)
    expect(v).toMatchObject({ badge: 'Syncing', line: 'Reading canvas.example.edu…', syncing: true })
  })

  it('signed out offers the Canvas login, in attention (not warn) colours', () => {
    const v = statusView({ ...EMPTY_STATUS, phase: 'signed_out', message: 'Log into canvas.example.edu so Runway can read your classes.' }, 'canvas.example.edu', NOW)
    expect(v).toMatchObject({ tone: 'attention', badge: 'Log into Canvas', showCanvasLogin: true })
  })

  it('shows when announcements were last checked, and nothing before the first check', () => {
    expect(statusView({ ...EMPTY_STATUS, phase: 'idle', lastCheckAt: '2026-12-05T17:56:00Z' }, 'h', NOW).checkLine)
      .toBe('Checked announcements 4 min ago')
    expect(statusView({ ...EMPTY_STATUS, phase: 'idle' }, 'h', NOW).checkLine).toBeNull()
  })

  it('missing Canvas access shows "Allow access" instead of "Sync now"', () => {
    const v = statusView({ ...EMPTY_STATUS, phase: 'needs_access', message: 'Allow Runway to read h so it can sync your classes.' }, 'h', NOW)
    expect(v).toMatchObject({ tone: 'attention', badge: 'Allow access', showAllow: true, showCanvasLogin: false, syncing: false })
    expect(statusView({ ...EMPTY_STATUS, phase: 'idle' }, 'h', NOW).showAllow).toBe(false)
  })

  it('an error is calm: it will retry', () => {
    const v = statusView({ ...EMPTY_STATUS, phase: 'error', message: "Couldn't reach Runway. It will try again soon." }, 'h', NOW)
    expect(v.badge).toBe('Will retry')
    expect(v.tone).toBe('attention')
  })
})
