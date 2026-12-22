import { describe, expect, it } from 'vitest'
import { canvasHost, currentLine, percent, splitLine } from '../../src/lib/syncLog.ts'

describe('sync log helpers (Connect screen)', () => {
  it('splits a line at the first " · " only', () => {
    expect(splitLine('Found your courses · 5 courses')).toEqual({ label: 'Found your courses', count: '5 courses' })
    expect(splitLine('Read assignments and announcements · 58 · 41')).toEqual({ label: 'Read assignments and announcements', count: '58 · 41' })
    expect(splitLine('Connected to canvas.wisc.edu')).toEqual({ label: 'Connected to canvas.wisc.edu', count: '' })
  })

  it('finds the line in progress', () => {
    expect(currentLine([{ text: 'a', done: true }, { text: 'b', done: false }])).toBe(1)
    expect(currentLine([{ text: 'a', done: true }])).toBe(-1)
    expect(currentLine([])).toBe(-1)
  })

  it('reads the Canvas host from the first finished line', () => {
    expect(canvasHost([{ text: 'Connected to canvas.wisc.edu', done: true }])).toBe('canvas.wisc.edu')
    expect(canvasHost([{ text: 'Connecting to canvas.wisc.edu…', done: false }])).toBeNull()
    expect(canvasHost([{ text: 'Found your courses · 5 courses', done: true }])).toBeNull()
    expect(canvasHost([])).toBeNull()
  })

  it('clamps progress to a whole percent', () => {
    expect(percent(0.57)).toBe(57)
    expect(percent(1)).toBe(100)
    expect(percent(1.4)).toBe(100)
    expect(percent(-0.2)).toBe(0)
    expect(percent(Number.NaN)).toBe(0)
  })
})
