import type { PlanBlock, PlanTerm } from '@/data/contract'

/** Week grid geometry (DESIGN §4.3): 8 am to midnight, 40px per hour. */
export const HOUR_PX = 40
export const FIRST_HOUR = 8
export const LAST_HOUR = 24
const clamp = (h: number) => Math.min(LAST_HOUR, Math.max(FIRST_HOUR, h))
/** top = (start − 8) × 40 + 2 */
export const blockTop = (start: number) => (clamp(start) - FIRST_HOUR) * HOUR_PX + 2
/** height = duration × 40 − 4 (at least 12px so a very short block stays visible) */
export const blockHeight = (start: number, end: number) => Math.max(12, (clamp(end) - clamp(start)) * HOUR_PX - 4)

/** Term view default selection: the next Crunch week (INTERACTIONS 02 busyness module), else this week. */
export function defaultWeek(term: PlanTerm): string {
  const upcoming = term.weeks.filter((w) => !w.past && w.weekStart >= term.currentWeekStart)
  return (upcoming.find((w) => w.band === 'Crunch') ?? upcoming[0] ?? term.weeks[0])?.weekStart ?? ''
}

/**
 * "Session 2 of 3" for blocks that prepare the same item. The planner splits a long prep into sessions of up to
 * two hours, so three tiles with one name are three sessions, not a duplicate. Only items with two or more
 * sessions in the week get a number. Keyed by block id.
 */
export function sessionLabels(blocks: Pick<PlanBlock, 'id' | 'classKey' | 'title' | 'startsAt' | 'forItem'>[]): Map<string, { n: number; of: number }> {
  const groups = new Map<string, typeof blocks>()
  for (const b of blocks) {
    const key = `${b.classKey}|${b.forItem?.title ?? b.title}`
    groups.set(key, [...(groups.get(key) ?? []), b])
  }
  const out = new Map<string, { n: number; of: number }>()
  for (const g of groups.values()) {
    if (g.length < 2) continue
    const sorted = [...g].sort((a, b) => a.startsAt.localeCompare(b.startsAt))
    sorted.forEach((b, i) => out.set(b.id, { n: i + 1, of: sorted.length }))
  }
  return out
}
