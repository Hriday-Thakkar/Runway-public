import { describe, expect, it } from 'vitest'
import type { DecisionCard } from '@/data/contract'
import { NOTHING_CHANGED, answerLine } from './cards'

const base: DecisionCard = {
  id: 'dc_1',
  kind: 'question',
  state: 'answered',
  classKey: 'ECON',
  title: 'Is Quiz 8 moving?',
  createdAt: '2026-11-30T09:12:00-06:00',
  explanation: { text: null, state: 'basic', numbersChecked: false },
  changed: null,
  effects: [],
  quote: null,
  certainty: 0.48,
  actions: ['change_answer', 'see_source'],
}

describe('answerLine', () => {
  it('never says a date moved when the card has no date (an unsure question answered yes)', () => {
    const line = answerLine({ ...base, answer: 'yes' })
    expect(line).toBe(NOTHING_CHANGED)
    expect(line).not.toMatch(/is now|moved with it/)
  })

  it('keeps a no on an unsure question honest', () => {
    const line = answerLine({ ...base, answer: 'no', date: { item: 'ECON 101 Quiz 8', from: '2026-12-03T23:59:00-06:00', to: '2026-12-10T23:59:00-06:00' } })
    expect(line).toContain("your plan didn't change")
  })
})
