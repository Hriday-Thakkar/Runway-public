import type { ClassStanding } from '@/data/contract'

const one = (n: number) => (Math.round(n * 10) / 10).toString()
const points = (n: number) => `${one(n)} ${one(n) === '1' ? 'point' : 'points'}`

/**
 * Where a grade sits on the class's own letter scale, in words first (DESIGN 8):
 * "B · 1.4 points above the B line · 3.6 to AB (88%)". The top letter has no next step.
 */
export function standingLine(s: ClassStanding): string {
  const above = `${s.letter} · ${points(s.pointsAboveFloor)} above the ${s.letter} line`
  if (s.nextLetter === null || s.pointsToNext === null || s.nextAtPct === null) return above
  return `${above} · ${one(s.pointsToNext)} to ${s.nextLetter} (${one(s.nextAtPct)}%)`
}

/** "late_work" -> "Late work": the topic words the syllabus reader files a policy under. */
export function topicLabel(topic: string | null): string {
  const words = (topic ?? '').replace(/[_-]+/g, ' ').trim()
  return words ? words[0].toUpperCase() + words.slice(1) : 'Policy'
}
