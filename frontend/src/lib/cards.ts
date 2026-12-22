import { DEMO_TAIL, LOCAL_ONLY } from '@/data/mode'
import type { DecisionCard } from '@/data/contract'
import { clock, parseLocal, weekdayMonthDay } from './format'

/** "STAT 301 Midterm 2" -> "Midterm 2"; "ECON 101 Quiz 8" -> "Quiz 8" (drops the course code). */
export const itemShort = (item: string) => item.replace(/^[A-Z][A-Z ]*\d{3}\s+/, '')

/** Dates on a card in DESIGN copy form: from/to "Wed Dec 9", short "Dec 9". */
export function dateWords(card: DecisionCard) {
  const fmt = (iso?: string) => (iso ? weekdayMonthDay(parseLocal(iso)) : '')
  const from = fmt(card.date?.from)
  const to = fmt(card.date?.to)
  const short = (s: string) => s.split(' ').slice(1).join(' ')
  return { from, to, fromShort: short(from), toShort: short(to) }
}

/** "Today, 9:12 am" for today's cards, otherwise "Sun Nov 29". */
export function whenLabel(createdAt: string, today: string): string {
  const d = parseLocal(createdAt)
  const sameDay = createdAt.slice(0, 10) === today.slice(0, 10)
  if (sameDay) return createdAt.includes('T') ? `Today, ${clock(d)}` : 'Today'
  return weekdayMonthDay(d)
}

export const NOTHING_CHANGED =
  'You said yes. Runway had no new date to apply, so nothing changed. If a date moved, check the announcement and Canvas.'

export const BASIC_LINE = "Explanation will appear when Runway's AI is back."

/**
 * "You said yes. Quiz 8 is now Thu Dec 10 and your ECON prep moved with it." With `LOCAL_ONLY` (demo data) the
 * prep doesn't move, so it says so instead (QA1 C5).
 */
export function answerLine(card: DecisionCard): string {
  const d = dateWords(card)
  const item = card.date ? itemShort(card.date.item) : 'It'
  // A "yes" with no date on the card: Runway had no new date to apply (the question was an unsure one), so the
  // server changed nothing and said so. Never claim a move the API did not make (QA1 C5).
  if (card.answer === 'yes' && !card.date) return NOTHING_CHANGED
  if (card.answer !== 'yes') return `You said no. ${item} stays ${d.from} and your plan didn't change.`
  return LOCAL_ONLY ? `You said yes. ${item} moved to ${d.to}. ${DEMO_TAIL}` : `You said yes. ${item} is now ${d.to} and your ${card.classKey} prep moved with it.`
}

/** "Date and plan reverted. Midterm 2 is back on Wed Dec 9." With demo data: "You kept Wed Dec 9 for Midterm 2. …" (QA1 H1). */
export function revertedLine(item: string, date: string): string {
  return LOCAL_ONLY ? `You kept ${date} for ${item}. ${DEMO_TAIL}` : `Date and plan reverted. ${item} is back on ${date}.`
}
