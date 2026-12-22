import { fetchRunway, type Runway } from './demo'
import type { CardAction, CardKind, CardState, DecisionActionResponse, DecisionCard, NotificationsResponse } from './contract'
import { demoFlags, wait } from './demoFlags'
import { api, ApiFailure, seg } from './api'
import { DEMO } from './mode'

// Demo stand-in for contract section 3.5 (GET /api/notifications, POST /api/decisions/{id}/...,
// POST /api/notifications/{id}/read). It turns design/data/demo-data.json into DecisionCards and
// keeps card state in memory, the way the server will. S5 replaces the three exported functions
// with fetch calls; screens and components do not change.

export type Tab = 'needs-you' | 'updates'
export type DecisionVerb = 'undo' | 'redo' | 'revert-date' | 'answer-yes' | 'answer-no'

/** The buttons a card allows, exactly as the table in contract 3.5. */
export function actionsFor(kind: CardKind, state: CardState, extra: CardAction[] = []): CardAction[] {
  if (kind === 'change') {
    if (state === 'undone') return ['redo_plan', 'revert_date', 'see_source']
    if (state === 'reverted') return ['redo_all', 'see_source']
    return ['undo_plan', 'revert_date', 'see_source']
  }
  if (kind === 'question') return state === 'answered' ? ['change_answer', 'see_source'] : ['answer_yes', 'answer_no', 'see_source']
  if (kind === 'held') return ['read_source']
  // update: optional undo/redo of a plan change, plus navigation
  if (extra.includes('undo_plan')) return [state === 'undone' ? 'redo_plan' : 'undo_plan', ...extra.filter((a) => a !== 'undo_plan')]
  return extra
}

const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']
const pad = (n: number) => String(n).padStart(2, '0')

/** "Thu Dec 10" -> "2026-12-10" in the term's year. */
export function isoFromLabel(label: string, year: number): string | null {
  const m = /\b(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec) (\d{1,2})\b/.exec(label)
  if (!m) return null
  return `${year}-${pad(MONTHS.indexOf(m[1]) + 1)}-${pad(Number(m[2]))}`
}

/** "Sun Nov 29" -> "2026-11-29"; "Today, 9:12 am" -> today at 09:12. */
export function createdAtFrom(when: string, today: string): string {
  const t = /Today, (\d{1,2}):(\d{2}) (am|pm)/.exec(when)
  if (t) {
    const h = (Number(t[1]) % 12) + (t[3] === 'pm' ? 12 : 0)
    return `${today}T${pad(h)}:${t[2]}`
  }
  return isoFromLabel(when, Number(today.slice(0, 4))) ?? today
}

function planFrom(text: string): { from: string; to: string } | undefined {
  const m = /\b(v\d+) → (v\d+)\b/.exec(text)
  return m ? { from: m[1], to: m[2] } : undefined
}

const classKeyFrom = (data: Runway, label: string) =>
  data.classes.find((c) => label.startsWith(c.code))?.key ?? data.classes.find((c) => label.includes(c.code))?.key ?? ''

/** demo-data.json -> DecisionCards (ids are stable so state survives refetches). */
export function cardsFromDemo(data: Runway): DecisionCard[] {
  const year = Number(data.today.slice(0, 4))
  const cards: DecisionCard[] = []
  data.notifications.needsYou.forEach((n, i) => {
    const kind: CardKind = n.type === 'question' ? 'question' : 'change'
    const classKey = classKeyFrom(data, n.class)
    const base = {
      id: `dc_n${i + 1}`,
      classKey,
      title: n.title,
      createdAt: createdAtFrom(n.when, data.today),
      quote: { text: n.quote, sourceId: `src_n${i + 1}`, sourceLabel: n.source },
    }
    if (kind === 'change') {
      const a = data.assessments.find((x) => x.key === classKey && 'movedFrom' in x && x.movedFrom)
      const effects: string[] = ('effects' in n ? n.effects : undefined) ?? []
      cards.push({
        ...base,
        kind,
        state: 'applied',
        explanation: { text: ('changed' in n ? n.changed : null) ?? null, state: 'ai', numbersChecked: true },
        changed: ('changed' in n ? n.changed : null) ?? null,
        effects,
        certainty: null,
        actions: actionsFor(kind, 'applied'),
        plan: planFrom(effects.join(' ')),
        date: a && 'movedFrom' in a && a.movedFrom ? { item: a.name, from: a.movedFrom, to: a.due } : undefined,
      })
    } else {
      // "Is ECON 101 Quiz 8 moving to Thu Dec 10?" -> the assessment it asks about and the proposed date
      const a = data.assessments.find((x) => x.key === classKey && n.title.includes(x.name.replace(`${n.class} `, '')))
      const to = isoFromLabel(n.title.split(' to ').pop() ?? '', year)
      cards.push({
        ...base,
        kind,
        state: 'open',
        explanation: { text: null, state: 'ai', numbersChecked: true },
        changed: null,
        effects: [],
        certainty: 'certainty' in n ? (n.certainty ?? null) : null,
        actions: actionsFor(kind, 'open'),
        date: a && to ? { item: a.name, from: a.due, to } : undefined,
      })
    }
  })
  data.notifications.updates.forEach((u, i) => {
    const held = u.title.includes('held for review')
    const kind: CardKind = held ? 'held' : 'update'
    const extra: CardAction[] = u.action === 'Undo' ? ['undo_plan'] : u.action === 'Open plan' ? ['open_plan'] : []
    cards.push({
      id: `dc_u${i + 1}`,
      kind,
      state: held ? 'open' : 'applied',
      classKey: classKeyFrom(data, u.title),
      title: u.title,
      createdAt: createdAtFrom(u.when, data.today),
      explanation: { text: u.body, state: 'ai', numbersChecked: true },
      changed: null,
      effects: [],
      quote: null,
      certainty: null,
      actions: actionsFor(kind, held ? 'open' : 'applied', extra),
      plan: planFrom(u.body),
    })
  })
  return cards
}

// ---- In-memory demo server ----

type Store = { cards: DecisionCard[]; extra: Record<string, CardAction[]>; acted: Set<string>; read: Set<string> }
let store: Store | null = null

async function getStore(): Promise<Store> {
  if (!store) {
    const flags = demoFlags()
    let cards = flags.empty ? [] : cardsFromDemo(await fetchRunway())
    if (flags.basic) cards = cards.map((c) => ({ ...c, explanation: { text: null, state: 'basic', numbersChecked: false } }))
    const extra: Record<string, CardAction[]> = {}
    for (const c of cards) if (c.kind === 'update') extra[c.id] = c.actions
    store = { cards, extra, acted: new Set(), read: new Set() }
  }
  return store
}

/** Needs you = change and question cards not yet marked read. */
const inNeedsYou = (s: Store, c: DecisionCard) => (c.kind === 'change' || c.kind === 'question') && !s.read.has(c.id)

/** Demo only: a change the student just made in Study Buddy joins Updates, already read. */
export async function addDemoCard(card: DecisionCard): Promise<void> {
  const s = await getStore()
  s.cards.unshift(card)
  s.read.add(card.id)
  s.acted.add(card.id)
}

/** A card still waiting for the student: an open question, or a change nobody has acted on yet. */
export const isUnresolved = (c: DecisionCard, acted: boolean) =>
  c.kind === 'question' ? c.state === 'open' : c.kind === 'change' ? !acted : false

const newestFirst = (a: DecisionCard, b: DecisionCard) => b.createdAt.localeCompare(a.createdAt)

export type NotificationsData = { needsYou: NotificationsResponse; updates: NotificationsResponse; unresolvedIds: string[] }

/** GET /api/notifications?tab=… for both tabs. `counts.needsYou` is the bell count (unresolved only). */
export async function fetchNotifications(): Promise<NotificationsData> {
  if (!DEMO) {
    const [needsYou, updates] = await Promise.all([
      api<NotificationsResponse>('/notifications?tab=needs-you'),
      api<NotificationsResponse>('/notifications?tab=updates'),
    ])
    // The server's bell rule (backend `is_unresolved`): an open question, or a change still applied.
    const unresolvedIds = needsYou.items.filter((c) => isUnresolved(c, c.state !== 'applied')).map((c) => c.id)
    return { needsYou, updates, unresolvedIds }
  }
  const flags = demoFlags()
  if (flags.delayMs) await wait(flags.delayMs)
  const s = await getStore()
  const needs = s.cards.filter((c) => inNeedsYou(s, c))
  // Read items join Updates at the top (they were resolved most recently), then the rest newest first.
  const readFirst = s.cards.filter((c) => s.read.has(c.id))
  const rest = s.cards.filter((c) => !inNeedsYou(s, c) && !s.read.has(c.id)).sort(newestFirst)
  const updates = [...readFirst, ...rest]
  const unresolvedIds = needs.filter((c) => isUnresolved(c, s.acted.has(c.id))).map((c) => c.id)
  const counts = { needsYou: unresolvedIds.length, updates: updates.length }
  return { needsYou: { items: needs, counts }, updates: { items: updates, counts }, unresolvedIds }
}

/** POST /api/decisions/{id}/undo | redo | revert-date | answer. Returns the updated card (contract `DecisionActionResponse.card`). */
export async function postDecision(id: string, verb: DecisionVerb): Promise<DecisionCard> {
  if (!DEMO) {
    const path = `/decisions/${seg(id)}`
    const call =
      verb === 'answer-yes' || verb === 'answer-no'
        ? api<DecisionActionResponse>(`${path}/answer`, { method: 'POST', body: { answer: verb === 'answer-yes' ? 'yes' : 'no' } })
        : verb === 'revert-date'
          ? api<DecisionActionResponse>(`${path}/revert-date`, { method: 'POST', body: { confirm: true } })
          : api<DecisionActionResponse>(`${path}/${verb}`, { method: 'POST' })
    return (await call).card
  }
  const flags = demoFlags()
  const s = await getStore()
  const i = s.cards.findIndex((c) => c.id === id)
  if (i < 0) throw new Error('not_found')
  if (flags.fail === verb) throw new Error('demo_failure')
  const c = s.cards[i]
  let state: CardState = c.state
  let answer = c.answer
  if (verb === 'undo') state = 'undone'
  else if (verb === 'redo') state = 'applied'
  else if (verb === 'revert-date') state = 'reverted'
  else if (verb === 'answer-yes' || verb === 'answer-no') {
    state = 'answered'
    answer = verb === 'answer-yes' ? 'yes' : 'no'
  }
  // "Change answer" reopens the question (the real API re-answers in one call; the demo reopens so the student can pick again).
  const next: DecisionCard = { ...c, state, answer: state === 'answered' ? answer : undefined, actions: actionsFor(c.kind, state, s.extra[c.id]) }
  s.cards[i] = next
  if (c.kind === 'change') s.acted.add(id)
  return next
}

/** Reopen a question card ("Change answer"). */
export async function reopenQuestion(id: string): Promise<DecisionCard> {
  if (!DEMO) {
    // The API re-answers in one call (POST …/answer), so "Change answer" only reopens the card on this page.
    const all = await fetchNotifications()
    const c = [...all.needsYou.items, ...all.updates.items].find((x) => x.id === id)
    if (!c) throw new ApiFailure(404, 'not_found', "We couldn't find that.")
    return { ...c, state: 'open', answer: undefined, actions: actionsFor('question', 'open') }
  }
  const s = await getStore()
  const i = s.cards.findIndex((c) => c.id === id)
  if (i < 0) throw new Error('not_found')
  const next: DecisionCard = { ...s.cards[i], state: 'open', answer: undefined, actions: actionsFor('question', 'open') }
  s.cards[i] = next
  return next
}

/** POST /api/notifications/{id}/read: a resolved item moves to Updates. */
export async function markRead(ids: string[]): Promise<void> {
  if (!DEMO) {
    for (const id of ids) {
      try {
        await api(`/notifications/${seg(id)}/read`, { method: 'POST' })
      } catch (e) {
        // Not on the API yet (contract 3.5 lists it); the card then stays in Needs you. Nothing to show.
        if (!(e instanceof ApiFailure && e.status === 404)) throw e
      }
    }
    return
  }
  const s = await getStore()
  for (const id of ids) s.read.add(id)
}

/** Tests only: start from the JSON again. */
export function resetDemoStore() {
  store = null
}
