// Demo stand-in for contract 3.3 (classes, confidence, sources). S5 swaps these for fetch calls.
import type { ClassDetail, ClassLabel, ConfidenceResult, GoalLetter, GoalResult, SourceDoc } from './contract'
import { fetchRunway, type Runway } from './demo'
import { demoFlags, wait } from './demoFlags'
import { api, isNotFound, seg } from './api'
import { DEMO } from './mode'

const r2 = (n: number) => Math.round(n * 100) / 100
const labelFor = (v: number): ClassLabel => (v >= 0.9 ? 'Strong' : v >= 0.7 ? 'On track' : 'Needs attention')
const short = (instructor: string) => instructor.replace(/^(Prof\.|Dr\.)\s+\S+\s+/, '$1 ')
/** Demo times are local "2026-12-11T11:00"; the API sends them with seconds and an offset. */
const local = (s: string) => (s.includes('T') ? `${s}:00-06:00` : s)
/** Typographic single quotes in quoted feedback: 'accept H0' -> ‘accept H0’. */
const curly = (s: string) => s.replace(/'([^']*)'/g, '‘$1’')

/** The student's own confidence per class (PUT /confidence writes here). */
const student = new Map<string, number>()

/** UW letter floors, as `app.engines.grades` has them. The real API derives the percent on the server. */
export const GOAL_FLOORS: Record<GoalLetter, number> = { A: 93, AB: 88, B: 83, BC: 78, C: 70 }
/** Goals the student set in this demo session (PUT /goal writes here). */
const goals = new Map<string, { letter: string; pct: number }>()
/** The demo goal for a class: what the student set this session, else the demo file's. */
export const demoGoal = <G extends { letter: string; pct: number } | null>(key: string, fallback: G) => goals.get(key.toUpperCase()) ?? fallback

function statDetail(d: Runway): ClassDetail {
  const s = d.stat301AfterQuiz3
  const c = d.classes.find((x) => x.key === 'STAT')!
  const mid = d.assessments.find((a) => a.key === 'STAT' && a.type === 'exam')!
  const fin = d.assessments.find((a) => a.key === 'STAT' && a.type === 'final')!
  const studentValue = student.get('STAT') ?? s.confidence.student
  const blend = r2((s.confidence.after + studentValue) / 2)
  const ids = ['src_quiz3', 'src_quiz3stats', 'src_gradebook', 'src_feedback_good', 'src_feedback_q4', 'src_history', 'src_ann_mid2']
  return {
    class: { key: c.key, code: c.code, name: c.name, instructor: c.instructor },
    grade: { canvas: s.canvasGrade, forConfidence: s.gradeForConfidence, letter: c.letter },
    goal: demoGoal(c.key, c.goal),
    confidence: { label: labelFor(blend), value: s.confidence.after, previous: s.confidence.before, reason: 'after Quiz 3', student: studentValue, blend },
    finalNeeded: s.finalNeeded,
    why: s.why.map((w, i) => ({ dir: w.dir as 'up' | 'down' | 'flat', text: w.text, source: { id: ids[i], label: w.source } })),
    standingNote: `You scored well above the class mean (${s.quiz3.classMean}%), so your grade counts as ${s.gradeForConfidence}% here instead of ${s.canvasGrade}%. Missed material still goes to What to study.`,
    toStudy: [
      // Demo fixture from the 03 mock-up: the planner places this block next week.
      { topic: 'p-values and conclusions', quote: curly(s.feedback[1]), quoteSource: `${short(c.instructor)} · Quiz 3 feedback`, inPlan: { blockId: 'blk_stat_dec7', startsAt: '2026-12-07T10:00:00-06:00', hours: 1.5 } },
      { topic: 'setting up hypotheses', quote: curly(s.feedback[0]), quoteSource: `${short(c.instructor)} · Quiz 3 feedback`, keep: true, inPlan: null },
    ],
    comingUp: [
      { title: 'Midterm 2', dueAt: local(mid.due), kind: 'exam', sourceNote: 'From announcement: “…moving from Wednesday Dec 9 to Friday, December 11…”' },
      { title: 'Final exam', dueAt: fin.due, kind: 'final', sourceNote: 'From syllabus, page 3' },
    ],
  }
}

/** Classes other than STAT have no AI write-up in the demo: only rows that follow from the data. */
function basicDetail(d: Runway, key: string): ClassDetail | null {
  const c = d.classes.find((x) => x.key === key)
  if (!c) return null
  const gap = r2(c.grade - c.goal.pct)
  const studentValue = student.get(key) ?? null
  const blend = studentValue === null ? c.confidence : r2((c.confidence + studentValue) / 2)
  const items = d.assessments.filter((a) => a.key === key).sort((a, b) => a.due.localeCompare(b.due))
  const blocks = d.thisWeek.blocks.filter((b) => b.key === key)
  const why: ClassDetail['why'] = [
    {
      dir: gap >= 0 ? 'up' : 'down',
      text: gap >= 0
        ? `Grade is ${c.grade}%, ${Math.abs(gap).toFixed(1)} points above your ${c.goal.letter} goal of ${c.goal.pct}%`
        : `Grade is ${c.grade}%, ${Math.abs(gap).toFixed(1)} points under your ${c.goal.letter} goal of ${c.goal.pct}%`,
      source: { id: `src_gradebook_${key}`, label: 'Canvas · Gradebook' },
    },
    { dir: 'up', text: `On time for ${d.thisWeek.onTimePct}% of work this term, ${d.thisWeek.avgDaysEarly} days early on average`, source: { id: 'src_history', label: 'Your submission history' } },
  ]
  return {
    class: { key: c.key, code: c.code, name: c.name, instructor: c.instructor },
    grade: { canvas: c.grade, forConfidence: c.grade, letter: c.letter },
    goal: demoGoal(key, c.goal),
    confidence: { label: labelFor(blend), value: c.confidence, previous: null, reason: null, student: studentValue, blend },
    finalNeeded: {},
    why,
    standingNote: null,
    toStudy: [...new Set(blocks.map((b) => b.title))].map((title) => {
      const first = blocks.find((b) => b.title === title)!
      // The first block's own length, not the topic's total: Plan shows two 1.5 h ECON blocks, so "3 h" read as one block (QA1 L9).
      return { topic: title, quote: null, inPlan: { blockId: `blk_${key}_${first.day}_${first.start}`, startsAt: dayIso(d.today, first.day, first.start), hours: first.end - first.start } }
    }),
    comingUp: items.map((a) => ({
      title: a.name.replace(`${c.code} `, ''),
      dueAt: local(a.due),
      kind: a.type === 'final' ? 'final' : a.type === 'exam' ? 'exam' : 'assignment',
      sourceNote: a.type === 'final' ? 'From syllabus' : 'From Canvas',
    })),
  }
}

const DAYS = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun']
function dayIso(weekStart: string, day: string, hour: number) {
  const [y, m, dd] = weekStart.split('-').map(Number)
  const date = new Date(y, m - 1, dd + DAYS.indexOf(day))
  const p = (n: number) => String(n).padStart(2, '0')
  return `${date.getFullYear()}-${p(date.getMonth() + 1)}-${p(date.getDate())}T${p(Math.floor(hour))}:${p(Math.round((hour % 1) * 60))}:00-06:00`
}

/** GET /api/classes/{key}. Null when the student has no such class (404). */
export async function fetchClass(key: string): Promise<ClassDetail | null> {
  if (!DEMO) {
    try {
      return await api<ClassDetail>(`/classes/${seg(key.toUpperCase())}`)
    } catch (e) {
      if (isNotFound(e)) return null
      throw e
    }
  }
  const flags = demoFlags()
  if (flags.delayMs) await wait(flags.delayMs)
  if (flags.fail === 'class') throw new Error('demo_failure')
  const d = await fetchRunway()
  const k = key.toUpperCase()
  return k === 'STAT' ? statDetail(d) : basicDetail(d, k)
}

/** PUT /api/classes/{key}/confidence. Values are 0 to 1. */
export async function putConfidence(key: string, value: number, runway: number): Promise<ConfidenceResult> {
  if (!DEMO) return api<ConfidenceResult>(`/classes/${seg(key.toUpperCase())}/confidence`, { method: 'PUT', body: { student: r2(value) } })
  if (demoFlags().fail === 'confidence') throw new Error('demo_failure')
  const v = r2(value)
  student.set(key.toUpperCase(), v)
  return { student: v, runway, blend: r2((runway + v) / 2) }
}

/** PUT /api/classes/{key}/goal. The server derives the percent from the letter. */
export async function putGoal(key: string, letter: GoalLetter): Promise<GoalResult> {
  if (!DEMO) return api<GoalResult>(`/classes/${seg(key.toUpperCase())}/goal`, { method: 'PUT', body: { letter } })
  if (demoFlags().fail === 'goal') throw new Error('demo_failure')
  const goal = { letter, pct: GOAL_FLOORS[letter] }
  goals.set(key.toUpperCase(), goal)
  // The demo has no engine: the confidence it already shows stays; the card says "Saved until you reload".
  const detail = await fetchClass(key)
  return { goal, confidence: detail?.confidence ?? null }
}

/** PUT /api/classes/{key}/syllabus: a syllabus the student pasted in. The read happens after the answer. */
export async function putSyllabus(key: string, text: string): Promise<{ status: 'queued' | 'saved' }> {
  if (!DEMO) return api<{ status: 'queued' | 'saved' }>(`/classes/${seg(key.toUpperCase())}/syllabus`, { method: 'PUT', body: { text } })
  if (demoFlags().fail === 'syllabus') throw new Error('demo_failure')
  return { status: 'queued' }
}

/** GET /api/sources/{id}. */
export async function fetchSource(id: string): Promise<SourceDoc | null> {
  if (!DEMO) {
    try {
      return await api<SourceDoc>(`/sources/${seg(id)}`)
    } catch (e) {
      if (isNotFound(e)) return null
      throw e
    }
  }
  if (demoFlags().fail === 'source') throw new Error('demo_failure')
  const d = await fetchRunway()
  return sourcesFrom(d)[id] ?? (id.startsWith('src_gradebook_') ? gradebookFor(d, id.slice('src_gradebook_'.length)) : null)
}

function gradebookFor(d: Runway, key: string): SourceDoc | null {
  const c = d.classes.find((x) => x.key === key)
  if (!c) return null
  return { id: `src_gradebook_${key}`, kind: 'gradebook', title: `${c.code} gradebook`, meta: `${c.code} · Canvas gradebook`, text: `Current grade: ${c.grade}% (${c.letter}).`, highlight: `${c.grade}%` }
}

function sourcesFrom(d: Runway): Record<string, SourceDoc> {
  const s = d.stat301AfterQuiz3
  const c = d.classes.find((x) => x.key === 'STAT')!
  const ann = d.notifications.needsYou.find((n) => 'quote' in n && String(n.quote).startsWith('Midterm 2'))
  const annText = ann && 'quote' in ann ? String(ann.quote) : 'Midterm 2 is moving from Wednesday Dec 9 to Friday, December 11, same time (11:00 am).'
  const fb = `${short(c.instructor)} · ${c.code} · Quiz 3 feedback`
  return {
    src_quiz3: { id: 'src_quiz3', kind: 'grade', title: 'Quiz 3 grade', meta: `${c.code} · Canvas gradebook`, text: `Quiz 3: ${s.quiz3.score} (${s.quiz3.pct}%).`, highlight: `${s.quiz3.score} (${s.quiz3.pct}%)` },
    src_quiz3stats: { id: 'src_quiz3stats', kind: 'stats', title: 'Quiz 3 statistics', meta: `${c.code} · Canvas quiz statistics`, text: `Class mean: ${s.quiz3.classMean}%. Your score: ${s.quiz3.pct}%.`, highlight: `Class mean: ${s.quiz3.classMean}%` },
    src_gradebook: { id: 'src_gradebook', kind: 'gradebook', title: `${c.code} gradebook`, meta: `${c.code} · Canvas gradebook`, text: `Current grade: ${s.canvasGrade}% (${c.letter}). Your goal: ${c.goal.letter} (${c.goal.pct}%).`, highlight: `${s.canvasGrade}%` },
    src_feedback_good: { id: 'src_feedback_good', kind: 'feedback', title: 'Quiz 3 feedback', meta: fb, text: curly(s.feedback.join(' ')), highlight: curly(s.feedback[0]) },
    src_feedback_q4: { id: 'src_feedback_q4', kind: 'feedback', title: 'Quiz 3 feedback', meta: fb, text: curly(s.feedback.join(' ')), highlight: curly(s.feedback[1]) },
    src_history: { id: 'src_history', kind: 'history', title: 'Your submission history', meta: 'Canvas submissions this term', text: `On time: ${d.thisWeek.onTimePct}% of work this term. Average: ${d.thisWeek.avgDaysEarly} days early.`, highlight: `${d.thisWeek.onTimePct}%` },
    src_ann_mid2: { id: 'src_ann_mid2', kind: 'announcement', title: 'Midterm 2 date change', meta: `${c.instructor} · ${c.code} · Canvas announcement`, text: annText, highlight: 'from Wednesday Dec 9 to Friday, December 11' },
  }
}
