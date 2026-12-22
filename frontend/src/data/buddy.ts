import { fetchRunway } from './demo'
import type { BuddyBlockStep, BuddyBlocksApplied, BuddyProposal, BuddyReply, DecisionActionResponse, DecisionCard } from './contract'
import { api } from './api'
import { DEMO, DEMO_TAIL } from './mode'
import { addDemoCard } from './notifications'
import { wait } from './demoFlags'

// Study Buddy corrections (POST /api/buddy/corrections and .../apply). The server's model reads which
// item the student means; code checks it; nothing changes until Apply. The demo stand-in below only
// matches words, so screenshots and Playwright run without a model.

export const NOT_A_CORRECTION =
  'I can fix items Runway read from Canvas (cancelled, only a placeholder, or moved), mark an item done, and add or remove study blocks. For example “LIS Exam 2 was cancelled”, “I finished the STAT project” or “remove Saturday’s LIS blocks”.'
const NO_MATCH = 'I couldn’t tell which item you mean. Say the class and the name, for example “STAT Midterm 2 moved to Friday”.'
const NOTHING = 'Nothing changes until you press Apply.'
const NO_BLOCKS = 'I couldn’t find those study blocks in your plan. Say the class and the day.'
const NO_ITEM_TO_STUDY = 'I couldn’t tell which class to add study time for. Say the class, for example “add 2 hours for STAT 301 on Dec 10”.'
const NEED_LENGTH = 'How long should the study block be? Say it in hours or minutes, from 30 minutes to 6 hours.'

export async function sendBuddyMessage(text: string): Promise<BuddyReply> {
  if (!DEMO) return api<BuddyReply>('/buddy/corrections', { method: 'POST', body: { text } })
  await wait(400)
  return demoReply(text)
}

/** POST /api/buddy/blocks/apply: remove study blocks or add one; `undo` holds the steps that put it back. */
export async function applyBuddyBlocks(p: BuddyProposal): Promise<BuddyBlocksApplied> {
  const step: BuddyBlockStep =
    p.kind === 'remove_blocks'
      ? { kind: 'remove_blocks', blockIds: p.blocks.map((b) => b.id) }
      : { kind: 'add_block', assessmentId: p.assessmentId, start: p.start ?? '', minutes: p.minutes ?? 0 }
  return runBlockStep(step, p)
}

/** Undo: post each step, in order. */
export async function undoBuddyBlocks(steps: BuddyBlockStep[]): Promise<void> {
  for (const step of steps) {
    if (DEMO) await wait(200)
    else await api<BuddyBlocksApplied>('/buddy/blocks/apply', { method: 'POST', body: step })
  }
}

async function runBlockStep(step: BuddyBlockStep, p: BuddyProposal): Promise<BuddyBlocksApplied> {
  if (!DEMO) return api<BuddyBlocksApplied>('/buddy/blocks/apply', { method: 'POST', body: step })
  await wait(300)
  // Says what the demo really did: nothing on the Plan screen changes.
  const note =
    p.kind === 'remove_blocks'
      ? `Removed ${p.blocks.length} ${p.classKey} study ${p.blocks.length === 1 ? 'block' : 'blocks'}. ${DEMO_TAIL}`
      : `Added ${(p.minutes ?? 0) / 60} h of ${p.classKey} study. ${DEMO_TAIL}`
  return { note, planVersion: 'v0', undo: [] }
}

export async function applyBuddyProposal(p: BuddyProposal, said: string): Promise<DecisionCard> {
  if (!DEMO) {
    const body = { assessmentId: p.assessmentId, kind: p.kind, newDue: p.newDue, said }
    return (await api<DecisionActionResponse>('/buddy/corrections/apply', { method: 'POST', body })).card
  }
  await wait(300)
  const card: DecisionCard = {
    id: `dc_buddy_${p.assessmentId}`,
    kind: 'change',
    state: 'applied',
    classKey: p.classKey,
    title: `${p.item.split(' ').slice(2).join(' ') || p.item} ${p.kind === 'completion' ? 'marked done' : 'cancelled'}`,
    createdAt: (await fetchRunway()).today,
    explanation: { text: 'You told Runway this in Study Buddy, so it changed the item and re-planned. If that was a mistake, undo it here.', state: 'ai', numbersChecked: false },
    changed: null,
    effects: [p.kind === 'completion' ? 'Due date: marked done' : 'Due date: cancelled', 'Plan: unchanged'],
    quote: said ? { text: said, sourceId: '', sourceLabel: 'You, in Study Buddy' } : null,
    certainty: null,
    actions: ['revert_date', 'see_source'],
  }
  demoCancelled.add(p.assessmentId)
  await addDemoCard(card)
  return card
}

/** Demo only: items cancelled this session are no longer offered. */
const demoCancelled = new Set<string>()
const demoId = (name: string) => name.toLowerCase().replace(/[^a-z0-9]+/g, '-')

const words = (s: string) => new Set(s.toLowerCase().match(/[a-z]+|\d+/g) ?? [])
const STOP = new Set(['the', 'a', 'an', 'of', 'my', 'is', 'was', 'it', 'to', 'and', 'got', 'just', 'only'])

const DAY_NAMES = ['mon', 'tue', 'wed', 'thu', 'fri', 'sat', 'sun']
const hhmm = (h: number) => `${String(Math.floor(h)).padStart(2, '0')}:${String(Math.round((h % 1) * 60)).padStart(2, '0')}`
const addDaysIso = (iso: string, n: number) => {
  const [y, m, d] = iso.slice(0, 10).split('-').map(Number)
  const t = new Date(y, m - 1, d + n)
  return `${t.getFullYear()}-${String(t.getMonth() + 1).padStart(2, '0')}-${String(t.getDate()).padStart(2, '0')}`
}

async function demoBlocks(text: string): Promise<BuddyReply | null> {
  const wantsRemove = /\b(remove|delete|take out|drop|get rid of)\b/i.test(text) && /block|study|session/i.test(text)
  const wantsAdd = /\b(add|schedule|book)\b/i.test(text) && /block|study|session|hours?|hrs?|minutes?/i.test(text)
  if (!wantsRemove && !wantsAdd) return null
  const data = await fetchRunway()
  const said = words(text)
  const key = [...new Set(data.assessments.map((a) => a.key))].find((k) => said.has(k.toLowerCase()))
  if (!key) return { reply: wantsRemove ? NO_BLOCKS : NO_ITEM_TO_STUDY, proposals: [] }
  const weekStart = data.today.slice(0, 10)
  if (wantsRemove) {
    const days = new Set(DAY_NAMES.filter((d) => [...said].some((w) => w.startsWith(d))))
    const hits = data.thisWeek.blocks.filter((b) => b.key === key && (!days.size || days.has(b.day.toLowerCase())))
    if (!hits.length) return { reply: NO_BLOCKS, proposals: [] }
    const at = (day: string, h: number) => `${addDaysIso(weekStart, Math.max(0, DAY_NAMES.indexOf(day.toLowerCase())))}T${hhmm(h)}`
    const blocks = hits.map((b) => ({ id: `${b.key}-${b.day}-${b.start}`, start: at(b.day, b.start), end: at(b.day, b.end) }))
    const proposal: BuddyProposal = {
      assessmentId: demoId(hits[0].title), classKey: key, item: `${key} study blocks`, kind: 'remove_blocks',
      placeholder: false, dueAt: null, newDue: null, blocks, start: null, minutes: null,
    }
    return { reply: `Take out ${blocks.length} ${key} study ${blocks.length === 1 ? 'block' : 'blocks'}? Then they stay out of your plan. ${NOTHING}`, proposals: [proposal] }
  }
  const hours = /(\d+(?:\.\d+)?)\s*(?:hours?|hrs?|h)\b/i.exec(text)
  const mins = /(\d+)\s*min/i.exec(text)
  const minutes = hours ? Math.round(Number(hours[1]) * 60) : mins ? Number(mins[1]) : 0
  if (minutes < 30 || minutes > 360 || minutes % 15) return { reply: NEED_LENGTH, proposals: [] }
  const item = data.assessments.find((a) => a.key === key)
  if (!item) return { reply: NO_ITEM_TO_STUDY, proposals: [] }
  const start = `${addDaysIso(weekStart, 2)}T16:00`
  const proposal: BuddyProposal = {
    assessmentId: demoId(item.name), classKey: key, item: item.name, kind: 'add_block',
    placeholder: false, dueAt: item.due, newDue: null, blocks: [], start, minutes,
  }
  return { reply: `Add ${minutes / 60} h of study for ${item.name} on Wed, 4:00 pm? ${NOTHING}`, proposals: [proposal] }
}

async function demoReply(text: string): Promise<BuddyReply> {
  const blocks = await demoBlocks(text)
  if (blocks) return blocks
  const said = words(text)
  const done = /\b(done|finished|completed?|submitted|turned in)\b/i.test(text)
  const cancel = /cancel|placeholder|not real|isn.t real|fake|won.t happen/i.test(text)
  if (!cancel && !done) return { reply: NOT_A_CORRECTION, proposals: [] }
  const data = await fetchRunway()
  const scored = data.assessments
    .filter((a) => !demoCancelled.has(demoId(a.name)))
    .map((a) => ({ a, n: [...words(`${a.key} ${a.name}`)].filter((w) => !STOP.has(w) && said.has(w)).length }))
    .filter((x) => x.n >= 2)
    .sort((x, y) => y.n - x.n)
  const best = scored.filter((x) => x.n === scored[0]?.n).slice(0, 3)
  if (!best.length) return { reply: NO_MATCH, proposals: [] }
  const placeholder = !done && /placeholder|not real|isn.t real|fake/i.test(text)
  const kind = done && !cancel ? 'completion' : 'cancellation'
  const proposals: BuddyProposal[] = best.map(({ a }) => ({
    assessmentId: demoId(a.name),
    classKey: a.key,
    item: a.name,
    kind,
    placeholder,
    dueAt: a.due,
    newDue: null,
    blocks: [],
    start: null,
    minutes: null,
  }))
  if (proposals.length > 1) return { reply: 'More than one item could match. Which one do you mean?', proposals }
  const item = proposals[0].item
  return {
    reply:
      kind === 'completion'
        ? `${item} is done? Then I’ll mark it done and take it out of your plan. ${NOTHING}`
        : placeholder
          ? `${item} is only a placeholder? Then I’ll treat it as cancelled and take it out of your plan. ${NOTHING}`
          : `${item} is cancelled? Then I’ll take it out of your plan. ${NOTHING}`,
    proposals,
  }
}
