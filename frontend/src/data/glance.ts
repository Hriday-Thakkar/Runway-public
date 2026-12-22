import { fetchRunway, type Assessment, type Runway } from './demo'
import type { Band, ClassKey, ClassLabel, Glance, GlanceLane, OverlapWord } from './contract'
import { demoFlags, wait } from './demoFlags'
import { api, ApiFailure } from './api'
import { DEMO } from './mode'

/** A `YYYY-MM-DD` week start for a query string; anything else is refused before the call. */
function dateParam(week: string): string {
  if (!/^\d{4}-\d{2}-\d{2}$/.test(week)) throw new ApiFailure(400, 'validation_failed', 'That week is not a date.')
  return week
}

// Demo stand-in for contract section 3.4, week at a glance (GET /api/plan/glance?week=…,
// POST /api/plan/glance/preview). Prep start dates come from the display rule in demo-data.json
// (`leadDaysDisplayRule`: lead = days for the confidence level + extra days for the assessment type);
// the real planner supplies its own start dates. S5 replaces these functions with fetch calls.

const DAYS = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun']
const pad = (n: number) => String(n).padStart(2, '0')

/** "2026-11-30" + 2 days -> "2026-12-02" (local dates, no time zone). */
function addDaysIso(day: string, n: number): string {
  const [y, m, d] = day.split('-').map(Number)
  const t = new Date(y, m - 1, d + n)
  return `${t.getFullYear()}-${pad(t.getMonth() + 1)}-${pad(t.getDate())}`
}

const dayOf = (iso: string) => iso.slice(0, 10)

/** Overlap words follow DESIGN §4.4: Calm 0–2, Busy 3–4, Overlap 5+. */
export function overlapWord(count: number): OverlapWord {
  return count >= 5 ? 'Overlap' : count >= 3 ? 'Busy' : 'Calm'
}

function leadDays(data: Runway, label: ClassLabel, type: string): number {
  const rule = data.leadDaysDisplayRule
  const extra = (rule.extra as Record<string, number>)[type] ?? 0
  return rule[label] + extra
}

/** "COMP SCI 400" -> "COMP SCI" */
const coursePrefix = (code: string) => code.replace(/\s*\d+\w*$/, '')

/** The noun a summary uses for an assessment: midterm, final, project, essay, quiz, portfolio. */
function noun(a: Assessment): string {
  if (a.type === 'exam') return /midterm/i.test(a.name) ? 'midterm' : 'exam'
  if (a.type === 'final') return /final/i.test(a.name) ? 'final' : (a.name.split(' ').pop() ?? 'final').toLowerCase()
  return a.type
}

const COUNT = ['', 'a', 'two', 'three', 'four', 'five', 'six', 'seven', 'eight', 'nine']
function counted(n: number, word: string): string {
  if (n === 1) return `${/^[aeiou]/.test(word) ? 'an' : 'a'} ${word}`
  return `${COUNT[n] ?? n} ${word}s`
}
const cap = (s: string) => s.charAt(0).toUpperCase() + s.slice(1)

/** "Two midterms and a project land Tue–Fri, and finals prep starts underneath them. …" */
function summaryOf(lanes: GlanceLane[], byId: Map<string, Assessment>, weekStart: string): string {
  const weekEnd = addDaysIso(weekStart, 6)
  const due = lanes.filter((l) => !l.endsAfterWeek && dayOf(l.dueAt) >= weekStart)
  const tail = 'Runway staggers the starts so no day carries everything.'
  if (due.length === 0) return lanes.length ? `Nothing is due this week, and prep for what comes next runs underneath. ${tail}` : 'Nothing is due this week.'
  const groups = new Map<string, number>()
  for (const l of due) {
    const w = noun(byId.get(l.assessmentId)!)
    groups.set(w, (groups.get(w) ?? 0) + 1)
  }
  // Biggest group first; ties keep due-date order.
  const parts = [...groups.entries()].sort((a, b) => b[1] - a[1]).map(([w, n]) => counted(n, w))
  const list = parts.length > 1 ? `${parts.slice(0, -1).join(', ')} and ${parts.at(-1)}` : parts[0]
  const first = DAYS[dayIndex(weekStart, dayOf(due[0].dueAt))]
  const last = DAYS[dayIndex(weekStart, dayOf(due.at(-1)!.dueAt))]
  const when = first === last ? `on ${first}` : `${first}–${last}`
  const finalsStart = lanes.some(
    (l) => byId.get(l.assessmentId)!.type === 'final' && l.prepStartsOn >= weekStart && l.prepStartsOn <= weekEnd && !due.includes(l),
  )
  const under = finalsStart ? ', and finals prep starts underneath them' : ''
  return `${cap(list)} ${due.length === 1 ? 'lands' : 'land'} ${when}${under}. ${tail}`
}

function dayIndex(weekStart: string, day: string): number {
  for (let i = 0; i < 7; i++) if (addDaysIso(weekStart, i) === day) return i
  return 0
}

/** Calendar events for a week: this week's events as they are; shifts repeat every week. */
function calendarOf(data: Runway, weekStart: string): Glance['calendar'] {
  const thisWeek = data.today.slice(0, 10)
  const events = weekStart === thisWeek ? data.thisWeek.calendar : data.thisWeek.calendar.filter((e) => /^Shift\b/.test(e.title))
  return events.map((e) => {
    const day = addDaysIso(weekStart, DAYS.indexOf(e.day))
    const t = (h: number) => `${day}T${pad(Math.floor(h))}:${pad(Math.round((h % 1) * 60))}`
    return { title: e.title, startsAt: t(e.start), endsAt: t(e.end) }
  })
}

export function glanceOf(data: Runway, weekStart: string, overrides: Record<ClassKey, ClassLabel> = {}, empty = false): Glance {
  const weekEnd = addDaysIso(weekStart, 6)
  const labelOf = (key: ClassKey): ClassLabel => overrides[key] ?? (data.classes.find((c) => c.key === key)?.label as ClassLabel) ?? 'On track'
  const byId = new Map<string, Assessment>()

  const lanes: GlanceLane[] = empty
    ? []
    : data.assessments
        .map((a, i) => {
          const id = `asm_${i + 1}`
          byId.set(id, a)
          const label = labelOf(a.key)
          const lead = leadDays(data, label, a.type)
          const prepStartsOn = addDaysIso(dayOf(a.due), -lead)
          return {
            assessmentId: id,
            classKey: a.key,
            name: a.name,
            short: a.short,
            label,
            prepStartsOn,
            dueAt: a.due,
            startedBeforeWeek: prepStartsOn < weekStart,
            endsAfterWeek: dayOf(a.due) > weekEnd,
            startsAheadDays: lead,
          }
        })
        .filter((l) => l.prepStartsOn <= weekEnd && dayOf(l.dueAt) >= weekStart)
        .sort((x, y) => x.dueAt.localeCompare(y.dueAt))

  const overlap = DAYS.map((_, i) => {
    const date = addDaysIso(weekStart, i)
    const count = lanes.filter((l) => l.prepStartsOn <= date && date <= dayOf(l.dueAt)).length
    return { date, count, word: overlapWord(count) }
  })

  const band = (data.busyness.find((w) => w.week === weekStart)?.band ?? 'Normal') as Band
  const peak = overlap.reduce((best, d, i) => (d.count > overlap[best].count ? i : best), 0)
  const text =
    overlap[peak].count >= 3 ? `${band} week: ${overlap[peak].count} things overlap on ${DAYS[peak]}` : `${band} week: prep is spread out`

  const thisWeek = data.today.slice(0, 10)
  return {
    weekStart,
    weeks: data.busyness.filter((w) => w.week >= thisWeek).map((w) => ({ weekStart: w.week, label: w.week === thisWeek ? monthLabel(w.week) : w.label })),
    headline: { band, text },
    summary: summaryOf(lanes, byId, weekStart),
    confidenceChips: data.classes.map((c) => ({ classKey: c.key, name: coursePrefix(c.code), label: labelOf(c.key) })),
    lanes,
    overlap,
    calendar: calendarOf(data, weekStart),
  }
}

const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']
/** "2026-11-30" -> "Nov 30" */
function monthLabel(day: string): string {
  const [, m, d] = day.split('-').map(Number)
  return `${MONTHS[m - 1]} ${d}`
}

/** The week the screen opens on: the next week (the one a student is planning for). */
function defaultWeek(data: Runway): string {
  return addDaysIso(data.today.slice(0, 10), 7)
}

async function prelude(action: 'glance' | 'preview') {
  const flags = demoFlags()
  if (flags.delayMs) await wait(flags.delayMs)
  if (flags.fail === action) throw new Error('demo_failure')
  return flags
}

/** GET /api/plan/glance?week=… (no week: the server picks the default week). */
export async function fetchGlance(week?: string): Promise<Glance> {
  if (!DEMO) return api<Glance>(week ? `/plan/glance?week=${dateParam(week)}` : '/plan/glance')
  const flags = await prelude('glance')
  const data = await fetchRunway()
  return glanceOf(data, week ?? defaultWeek(data), {}, flags.emptyGlance)
}

/** POST /api/plan/glance/preview: the same view with other confidence levels. Changes nothing. */
export async function previewGlance(week: string, confidenceOverrides: Record<ClassKey, ClassLabel>): Promise<Glance> {
  if (!DEMO) return api<Glance>('/plan/glance/preview', { method: 'POST', body: { week, confidenceOverrides } })
  const flags = await prelude('preview')
  const data = await fetchRunway()
  return glanceOf(data, week, confidenceOverrides, flags.emptyGlance)
}
