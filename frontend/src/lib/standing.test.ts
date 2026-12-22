import { describe, expect, it } from 'vitest'
import { standingLine, topicLabel } from './standing'

const base = { letter: 'B', floorPct: 83, pointsAboveFloor: 1.4, nextLetter: 'AB', nextAtPct: 88, pointsToNext: 3.6 }

describe('standingLine', () => {
  it('says the letter first, then the points', () => {
    expect(standingLine(base)).toBe('B · 1.4 points above the B line · 3.6 to AB (88%)')
  })
  it('has no next step at the top letter', () => {
    expect(standingLine({ ...base, letter: 'A', nextLetter: null, nextAtPct: null, pointsToNext: null })).toBe(
      'A · 1.4 points above the A line',
    )
  })
  it('rounds to one decimal and keeps "point" for exactly one', () => {
    expect(standingLine({ ...base, pointsAboveFloor: 1, pointsToNext: 2.04 })).toBe('B · 1 point above the B line · 2 to AB (88%)')
  })
})

describe('topicLabel', () => {
  it('turns a slug into words', () => {
    expect(topicLabel('late_work')).toBe('Late work')
    expect(topicLabel('academic-integrity')).toBe('Academic integrity')
  })
  it('never shows an empty label', () => {
    expect(topicLabel(null)).toBe('Policy')
    expect(topicLabel('  ')).toBe('Policy')
  })
})
