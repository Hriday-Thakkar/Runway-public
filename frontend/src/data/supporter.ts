import { fetchRunway } from './demo'
import type { BusyWeek, ClassLabel, NoteRequest, RosterResponse, SharingScope, SupporterClass, SupporterSummary, WeekLoad } from './contract'
import { demoFlags, wait } from './demoFlags'
import { api, ApiFailure, seg } from './api'
import { DEMO } from './mode'

// Demo stand-in for contract 3.8 (supporter roster, summary, notes). Signed in as the demo
// supporter (Kelly Brooks, academic advisor). S5 replaces these with `api()` calls.

async function step(action: string) {
  const flags = demoFlags()
  if (flags.delayMs) await wait(flags.delayMs)
  if (flags.fail === action) throw new ApiFailure(500, 'request_failed', "That request couldn't be completed.")
}

const scopesOf = (words: string) => words.toLowerCase().split(/,\s*/) as SharingScope[]

async function source() {
  const data = await fetchRunway()
  const r = data.supporterRoster
  const flags = demoFlags()
  const students = flags.noStudents ? [] : r.students.map((s) => {
    const shares = scopesOf(s.shares)
    // Test switch: Maya also shares grades.
    if (flags.supporterGrades && s.id === 'st_maya') shares.push('grades')
    const weeks: BusyWeek[] = s.weeks.map((load, i) => ({ start: r.weekStarts[i], load: load as WeekLoad }))
    return { ...s, shares, weeks }
  })
  return { data, r, students }
}

/** GET /api/supporter/students */
export async function fetchRoster(): Promise<RosterResponse> {
  if (!DEMO) return api<RosterResponse>('/supporter/students')
  await step('roster')
  const { r, students } = await source()
  return {
    supporter: { name: r.supporterName, initials: r.supporterInitials, role: r.supporterRole },
    students: students.map((s) => ({ id: s.id, name: s.name, meta: s.meta, shares: s.shares, labelCounts: s.labels as Partial<Record<ClassLabel, number>>, weeks: s.weeks, updatedAt: s.updatedAt })),
  }
}

/** GET /api/supporter/students/{id}/summary. Grades leave the server only when shared. */
export async function fetchSummary(id: string): Promise<SupporterSummary> {
  if (!DEMO) return api<SupporterSummary>(`/supporter/students/${seg(id)}/summary`)
  await step('summary')
  const { data, students } = await source()
  const s = students.find((x) => x.id === id)
  type Raw = { firstName: string; brief: SupporterSummary['brief']; classes: { key: string; code: string; label: string; grade?: number }[] }
  const sum = (data.supporterSummaries as Record<string, Raw>)[id]
  if (!s || !sum) throw new ApiFailure(404, 'not_found', 'This student does not share with you.')
  const grades = s.shares.includes('grades')
  const classes: SupporterClass[] = sum.classes.map((c) => {
    const row: SupporterClass = { key: c.key, code: c.code, label: c.label as ClassLabel }
    if (grades && typeof c.grade === 'number') row.grade = c.grade
    return row
  })
  return {
    student: { id, name: s.name, firstName: sum.firstName },
    shares: s.shares,
    updatedAt: s.updatedAt,
    brief: demoFlags().basic ? null : sum.brief,
    classes,
    weeks: s.weeks,
  }
}

/** POST /api/supporter/students/{id}/notes. The note shows in the student's Notifications › Updates. */
export async function sendNote(id: string, body: NoteRequest): Promise<void> {
  if (!DEMO) return void (await api(`/supporter/students/${seg(id)}/notes`, { method: 'POST', body }))
  await step('note')
  const text = body.text.trim()
  if (!text || text.length > 500) throw new ApiFailure(400, 'validation_failed', 'Write a note of up to 500 characters.', ['text'])
  if (!id) throw new ApiFailure(404, 'not_found', 'This student does not share with you.')
}
