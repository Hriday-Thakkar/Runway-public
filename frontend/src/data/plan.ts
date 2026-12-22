import { fetchRunway, type Runway } from './demo'
import type { Band, FreeSlotsResponse, PlanBlock, PlanTerm, PlanVersion, PlanVersionsResponse, PlanWeek, PlanWriteResponse, TermWeek } from './contract'
import { createdAtFrom } from './notifications'
import { demoFlags, wait } from './demoFlags'
import { api, ApiFailure, seg } from './api'
import { DEMO } from './mode'

// Demo stand-in for contract section 3.4 (GET /api/plan, /plan/term, /plan/versions,
// /plan/free-slots; POST restore, block done, block skip). It turns design/data/demo-data.json into
// the contract shapes and keeps plan state in memory, the way the server will. S5 replaces these
// functions with fetch calls; screens and components do not change.

const DAYS = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun']
const DAYS_LONG = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday']
const pad = (n: number) => String(n).padStart(2, '0')

/** "2026-11-30" + 2 days -> "2026-12-02" (local dates, no time zone). */
function addDaysIso(day: string, n: number): string {
  const [y, m, d] = day.split('-').map(Number)
  const t = new Date(y, m - 1, d + n)
  return `${t.getFullYear()}-${pad(t.getMonth() + 1)}-${pad(t.getDate())}`
}

/** Week start (Monday) + "Tue" + 14.5 -> "2026-12-01T14:30". */
function at(weekStart: string, day: string, hour: number): string {
  const h = Math.floor(hour)
  const mi = Math.round((hour - h) * 60)
  return `${addDaysIso(weekStart, Math.max(0, DAYS.indexOf(day)))}T${pad(h)}:${pad(mi)}`
}

/** "ECON 101 Quiz 8" -> "Quiz 8" */
const shortName = (name: string) => name.replace(/^[A-Z][A-Z ]*\d{3}\s+/, '')

function weekOf(data: Runway): PlanWeek {
  const weekStart = data.today.slice(0, 10)
  const weekEnd = addDaysIso(weekStart, 7)
  const inWeek = (iso: string) => iso.slice(0, 10) >= weekStart && iso.slice(0, 10) < weekEnd
  const tw = data.thisWeek
  const current = data.planHistory.find((v) => 'current' in v && v.current) ?? data.planHistory[0]
  const blocks: PlanBlock[] = tw.blocks.map((b, i) => {
    const forA = data.assessments.find((a) => a.key === b.key && a.type !== 'final' && b.title.startsWith(shortName(a.name)))
    return {
      id: `blk_${i + 1}`,
      classKey: b.key,
      title: b.title,
      startsAt: at(weekStart, b.day, b.start),
      endsAt: at(weekStart, b.day, b.end),
      done: false,
      why: { text: b.why, state: 'ai', numbersChecked: true },
      study: null,
      material: [],
      forItem: forA ? { title: forA.name, dueAt: forA.due } : null,
    }
  })
  const band = (data.busyness.find((w) => w.week === weekStart)?.band ?? 'Normal') as Band
  return {
    version: current.version,
    updatedAt: createdAtFrom(current.when, data.today),
    weekStart,
    totalHours: tw.totalHours,
    bandWord: band,
    quietNote: null,
    notEverythingFits: tw.notEverythingFits ?? null,
    blocks,
    events: tw.calendar.map((e, i) => ({ id: `ev_${i + 1}`, title: e.title, startsAt: at(weekStart, e.day, e.start), endsAt: at(weekStart, e.day, e.end) })),
    deadlines: data.assessments
      .filter((a) => a.type !== 'final' && inWeek(a.due))
      .map((a) => ({ classKey: a.key, title: `${a.key} ${shortName(a.name)}`, dueAt: a.due })),
  }
}

function termOf(data: Runway, week: PlanWeek): PlanTerm {
  const weeks: TermWeek[] = data.busyness.map((w) => {
    const end = addDaysIso(w.week, 7)
    const items: TermWeek['items'] = data.assessments
      .filter((a) => a.due.slice(0, 10) >= w.week && a.due.slice(0, 10) < end)
      .map((a) => ({ classKey: a.key, title: a.name, dueAt: a.due, kind: a.type === 'exam' || a.type === 'final' ? 'exam' : 'assignment' }))
    if (w.week === week.weekStart) {
      for (const e of week.events) items.push({ classKey: '', title: e.title, dueAt: e.startsAt, kind: 'event' })
    }
    return {
      weekStart: w.week,
      label: w.label,
      score: w.score,
      band: w.band as Band,
      past: 'past' in w ? Boolean(w.past) : false,
      summary: 'note' in w ? (w.note ?? null) : null,
      items,
    }
  })
  return { weeks, currentWeekStart: week.weekStart }
}

// ---- In-memory demo server ----

/** `today` and `now` are the demo clock (Mon Nov 30, 9:12 am): new versions are stamped with it, not the real clock (QA1 M3). */
type Store = { week: PlanWeek; term: PlanTerm; versions: PlanVersion[]; next: number; today: string; now: string }
let store: Store | null = null

async function getStore(): Promise<Store> {
  if (!store) {
    const data = await fetchRunway()
    const flags = demoFlags()
    let week = weekOf(data)
    if (flags.emptyPlan) week = { ...week, blocks: [], events: [], deadlines: [], totalHours: 0, notEverythingFits: null }
    if (flags.allFits) week = { ...week, notEverythingFits: null }
    if (flags.quietNote) week = { ...week, quietNote: flags.quietNote }
    if (flags.basicWhy) week = { ...week, blocks: week.blocks.map((b) => ({ ...b, why: { text: null, state: 'basic', numbersChecked: false } })) }
    const versions: PlanVersion[] = data.planHistory.map((v) => ({
      version: v.version,
      createdAt: createdAtFrom(v.when, data.today),
      reason: v.reason,
      current: 'current' in v ? Boolean(v.current) : false,
    }))
    const top = Math.max(...versions.map((v) => Number(v.version.slice(1)) || 0))
    const today = data.today.slice(0, 10)
    store = { week, term: termOf(data, week), versions, next: top + 1, today, now: `${today}T09:12` }
  }
  return store
}

async function read<T>(f: (s: Store) => T): Promise<T> {
  const flags = demoFlags()
  if (flags.delayMs) await wait(flags.delayMs)
  return f(await getStore())
}

const hoursOf = (b: PlanBlock) => (Date.parse(b.endsAt) - Date.parse(b.startsAt)) / 3_600_000

/** GET /api/plan?week=… */
export const fetchPlanWeek = (week?: string): Promise<PlanWeek> => {
  if (week !== undefined && !/^\d{4}-\d{2}-\d{2}$/.test(week)) return Promise.reject(new ApiFailure(400, 'validation_failed', 'That week is not a date.'))
  if (!DEMO) return api<PlanWeek>(week ? `/plan?week=${week}` : '/plan')
  // The demo holds one planned week; any other week reads as an empty one.
  return read((s) => (!week || week === s.week.weekStart ? s.week : { ...s.week, weekStart: week, totalHours: 0, bandWord: 'Light', quietNote: null, notEverythingFits: null, blocks: [], events: [], deadlines: [] }))
}
/** GET /api/plan/term */
export const fetchPlanTerm = (): Promise<PlanTerm> => (DEMO ? read((s) => s.term) : api<PlanTerm>('/plan/term'))
/** GET /api/plan/versions (newest first) */
export const fetchPlanVersions = (): Promise<PlanVersionsResponse> =>
  DEMO ? read((s) => ({ versions: s.versions })) : api<PlanVersionsResponse>('/plan/versions')

/** GET /api/plan/free-slots?week=…: gaps of at least 1 h between 8 am and 10 pm, from today on. */
export const fetchFreeSlots = (week?: string): Promise<FreeSlotsResponse> => {
  if (week !== undefined && !/^\d{4}-\d{2}-\d{2}$/.test(week)) return Promise.reject(new ApiFailure(400, 'validation_failed', 'That week is not a date.'))
  if (!DEMO) return api<FreeSlotsResponse>(week ? `/plan/free-slots?week=${week}` : '/plan/free-slots')
  return read((s) => {
    // The demo holds one planned week; any other week has no slots to offer.
    if (week && week !== s.week.weekStart) return { weekStart: week, slots: [] }
    const busy = [...s.week.blocks.map((b) => [b.startsAt, b.endsAt]), ...s.week.events.map((e) => [e.startsAt, e.endsAt])]
    const slots: FreeSlotsResponse['slots'] = []
    for (let d = 0; d < 7; d++) {
      const day = addDaysIso(s.week.weekStart, d)
      const taken = busy
        .filter(([a]) => a.startsWith(day))
        .map(([a, b]) => [Number(a.slice(11, 13)) + Number(a.slice(14, 16)) / 60, Number(b.slice(11, 13)) + Number(b.slice(14, 16)) / 60])
        .sort((x, y) => x[0] - y[0])
      let cursor = 8
      for (const [a, b] of [...taken, [22, 22]]) {
        if (a - cursor >= 1) slots.push({ startsAt: at(s.week.weekStart, DAYS[d], cursor), endsAt: at(s.week.weekStart, DAYS[d], a), hours: a - cursor })
        cursor = Math.max(cursor, b)
      }
    }
    return { weekStart: s.week.weekStart, slots }
  })
}

function failIf(action: string) {
  if (demoFlags().fail === action) throw new Error('demo_failure')
}

/** POST /api/plan/blocks/{id}/done with { done } */
export async function markBlockDone(id: string, done: boolean): Promise<PlanWriteResponse> {
  if (!DEMO) return api<PlanWriteResponse>(`/plan/blocks/${seg(id)}/done`, { method: 'POST', body: { done } })
  failIf('done')
  const s = await getStore()
  const b = s.week.blocks.find((x) => x.id === id)
  if (!b) throw new Error('not_found')
  if (done && b.startsAt.slice(0, 10) > s.today) throw new Error('not_started') // rule shared with the API (QA1 M2)
  s.week = { ...s.week, blocks: s.week.blocks.map((x) => (x.id === id ? { ...x, done } : x)) }
  return { plan: s.week, planVersion: s.week.version }
}

/** POST /api/plan/blocks/{id}/skip: the planner drops it quietly and saves a new version. */
export async function skipBlock(id: string): Promise<PlanWriteResponse> {
  if (!DEMO) return api<PlanWriteResponse>(`/plan/blocks/${seg(id)}/skip`, { method: 'POST' })
  failIf('skip')
  const s = await getStore()
  const b = s.week.blocks.find((x) => x.id === id)
  if (!b) throw new Error('not_found')
  if (b.done) throw new Error('block_done') // a done block is not skipped (QA1 M1)
  const day = DAYS_LONG[(new Date(b.startsAt).getDay() + 6) % 7]
  const version = `v${s.next++}`
  // Says what the demo really did (QA1): it removes the block; nothing places the time elsewhere until the planner runs.
  const note = `Skipped ${day}'s ${b.classKey} block. Its ${hoursOf(b)} h aren't planned anywhere yet.`
  s.week = {
    ...s.week,
    version,
    quietNote: note,
    totalHours: Math.round((s.week.totalHours - hoursOf(b)) * 10) / 10,
    blocks: s.week.blocks.filter((x) => x.id !== id),
  }
  s.versions = [
    { version, createdAt: s.now, reason: note, current: true },
    ...s.versions.map((v) => ({ ...v, current: false })),
  ]
  return { plan: s.week, planVersion: version }
}

/**
 * POST /api/plan/blocks/{id}/move with { startsAt }: the block keeps its length and a new version is saved.
 * The API refuses a time that passed, overlaps, ends after the due time or is over the daily study limit
 * (409 slot_unavailable, with a plain-words message). The demo checks overlap and due time only.
 */
export async function moveBlock(id: string, startsAt: string): Promise<PlanWriteResponse> {
  if (!DEMO) return api<PlanWriteResponse>(`/plan/blocks/${seg(id)}/move`, { method: 'POST', body: { startsAt } })
  failIf('move')
  const s = await getStore()
  const b = s.week.blocks.find((x) => x.id === id)
  if (!b) throw new Error('not_found')
  if (b.done) throw new Error('block_done')
  const mins = (Date.parse(b.endsAt) - Date.parse(b.startsAt)) / 60_000
  const from = new Date(startsAt.slice(0, 16))
  const to = new Date(from.getTime() + mins * 60_000)
  const local = (d: Date) => `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}`
  const startIso = local(from)
  const endIso = local(to)
  const clash = [...s.week.blocks.filter((x) => x.id !== id), ...s.week.events].some((x) => x.startsAt < endIso && startIso < x.endsAt)
  if (clash) throw new ApiFailure(409, 'slot_unavailable', 'That time overlaps something else in your plan.')
  if (b.forItem && endIso > b.forItem.dueAt.slice(0, 16) && b.forItem.dueAt.includes('T')) throw new ApiFailure(409, 'slot_unavailable', 'That time ends after it is due.')
  const was = DAYS_LONG[(new Date(b.startsAt).getDay() + 6) % 7]
  const version = `v${s.next++}`
  const h = from.getHours()
  const note = `Moved ${was}'s ${b.classKey} block to ${DAYS_LONG[(from.getDay() + 6) % 7]} at ${h % 12 || 12}:${pad(from.getMinutes())} ${h < 12 ? 'am' : 'pm'}.`
  s.week = { ...s.week, version, quietNote: note, blocks: s.week.blocks.map((x) => (x.id === id ? { ...x, startsAt: startIso, endsAt: endIso } : x)) }
  s.versions = [
    { version, createdAt: s.now, reason: note, current: true },
    ...s.versions.map((v) => ({ ...v, current: false })),
  ]
  return { plan: s.week, planVersion: version }
}

/** POST /api/plan/versions/{v}/restore with { basedOnVersion }: 409 plan_conflict if the plan moved on. */
export async function restoreVersion(version: string, basedOnVersion: string): Promise<PlanWriteResponse> {
  if (!DEMO) return api<PlanWriteResponse>(`/plan/versions/${seg(version)}/restore`, { method: 'POST', body: { basedOnVersion } })
  failIf('restore')
  const s = await getStore()
  if (s.week.version !== basedOnVersion) throw new Error('plan_conflict')
  if (!s.versions.some((v) => v.version === version)) throw new Error('not_found')
  s.versions = s.versions.map((v) => ({ ...v, current: v.version === version }))
  // The demo keeps only the current week's blocks, so a restore changes the version, not the grid. Say so, and
  // replace any older note (QA1 M4: "Skipped Monday's…" stayed after a restore).
  s.week = { ...s.week, version, quietNote: `Now on ${version}. This demo keeps only the current blocks, so the grid doesn't change.` }
  return { plan: s.week, planVersion: version }
}
