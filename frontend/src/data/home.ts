// Home and the class list (contract 3.3: GET /api/home, GET /api/classes).
// Demo: the same shapes built from design/data/demo-data.json, so the screens read one type in both modes.
import type { ClassesResponse, ClassSummary, Home } from './contract'
import { api } from './api'
import { DEMO } from './mode'
import { fetchRunway, type Runway } from './demo'
import { cardsFromDemo } from './notifications'
import { demoGoal } from './classes'
import { addDays, parseLocal, startOfDay } from '@/lib/format'

const pad = (n: number) => String(n).padStart(2, '0')
const isoDate = (d: Date) => `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`

/** Demo class -> contract `ClassSummary` ("STAT" -> colour token "class-stat"). */
export function summaryFromDemo(c: Runway['classes'][number]): ClassSummary {
  return {
    key: c.key,
    code: c.code,
    short: c.short,
    color: `class-${c.key.toLowerCase()}`,
    letter: c.letter,
    grade: c.grade,
    goal: demoGoal(c.key, c.goal),
    confidence: c.confidence,
    label: c.label as ClassSummary['label'],
    next: { item: c.next.item, dueAt: c.next.due },
  }
}

/** demo-data.json -> contract `Home`. The copy the 02 mock-up draws (calendar line, change explanation) lives here. */
export function homeFromDemo(r: Runway): Home {
  const today = parseLocal(r.today)
  const start = startOfDay(today)
  const inWeek = (d: Date) => d >= start && d <= addDays(start, 7)
  const dated = r.assessments.filter((a) => a.type !== 'final')
  const focus = r.classes.find((c) => c.label === 'Needs attention')
  const monday = addDays(start, -((today.getDay() + 6) % 7))
  const cards = cardsFromDemo(r)
  const change = cards.find((c) => c.kind === 'change') ?? null
  const stat = r.classes.find((c) => c.key === change?.classKey)
  return {
    today: r.today,
    term: { week: r.term.week, weeks: r.term.weeks },
    greeting: {
      firstName: r.student.name.split(' ')[0],
      dueThisWeek: dated.filter((a) => inWeek(parseLocal(a.due))).length,
      focusClassKey: focus?.key ?? null,
    },
    nextBlock: null,
    needsYou: cards.filter((c) => c.kind === 'change' || c.kind === 'question'),
    plannedThisWeek: { hours: r.thisWeek.totalHours, classCount: r.classes.length, onTimePct: r.thisWeek.onTimePct, avgDaysEarly: r.thisWeek.avgDaysEarly },
    classes: r.classes.map(summaryFromDemo),
    comingUp: dated
      .filter((a) => {
        const d = parseLocal(a.due)
        return d >= start && d < addDays(start, 14)
      })
      .map((a, i) => ({
        id: `as_${i + 1}`,
        classKey: a.key,
        title: a.name,
        dueAt: a.due,
        status: ('status' in a ? a.status : null) as Home['comingUp'][number]['status'],
        movedFrom: ('movedFrom' in a ? a.movedFrom : null) ?? null,
      })),
    hoursByDay: Object.values(r.thisWeek.hoursByDay).map((hours, i) => {
      const d = addDays(monday, i)
      return { date: isoDate(d), hours, isToday: isoDate(d) === r.today }
    }),
    plannedAround: ['Shifts Tue and Thu 5–9 pm', 'Career fair Wed', 'Dinner Sat'],
    comingWeeks: r.busyness
      .filter((b) => parseLocal(b.week) > today && 'note' in b)
      .map((b) => ({
        weekStart: b.week,
        band: b.band as Home['comingWeeks'][number]['band'],
        summary: 'exams' in b && b.exams === 4 ? '4 finals' : `${'exams' in b ? b.exams : 0} exams`,
      })),
    whatChanged:
      change && stat
        ? {
            ...change,
            explanation: {
              text: `${stat.instructor} posted the new date clearly, so Runway moved your ${stat.key} study time to finish the night before. Nothing else changed.`,
              state: 'ai',
              numbersChecked: true,
            },
            quote: change.quote && { ...change.quote, sourceLabel: `Canvas announcement · ${stat.instructor}` },
          }
        : null,
    alsoToday: cards
      .filter((c) => c.kind === 'held')
      .map((c) => ({ kind: c.kind, title: c.title, body: c.explanation.text ?? '', href: '/notifications' })),
  }
}

export async function fetchHome(): Promise<Home> {
  if (DEMO) return homeFromDemo(await fetchRunway())
  return api<Home>('/home')
}

export async function fetchClasses(): Promise<ClassesResponse> {
  if (DEMO) return { classes: (await fetchRunway()).classes.map(summaryFromDemo) }
  return api<ClassesResponse>('/classes')
}
