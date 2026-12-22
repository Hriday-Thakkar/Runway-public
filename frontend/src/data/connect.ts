import { fetchRunway } from './demo'
import type { Device, DevicesResponse, PairCodeResponse, SyncLine, SyncProgress } from './contract'
import { demoFlags, wait } from './demoFlags'
import { api, seg } from './api'
import { DEMO } from './mode'

// Demo stand-in for contract section 3.2 as the Connect screen uses it: POST /api/extension/pair-code,
// GET /api/extension/devices and GET /api/sync/{syncId}. It plays a first sync in memory, one line
// a second, the way the server's sync log grows. The real API replaces the three exported fetch
// functions; the screen does not change.
//
// With the real API (S5) the page learns the sync to follow from `latestSyncId` on
// GET /api/extension/devices (contract 3.2).

export type ConnectStatus = { devices: Device[]; syncId: string | null }

export const HEADLINE_RUNNING = 'Reading your classes…'
export const HEADLINE_DONE = 'All set. Your plan is ready.'
export const HEADLINE_FAILED = 'Something went wrong while reading your classes. It will retry.'

/** Where a demo session starts (flag `connect`). The default is the mock-up: paired, mid-sync. */
type Start = 'new' | 'syncing' | 'done' | 'failed'

const LINE_MS = 1000 // one log line a second
const PAIR_AFTER_MS = 2500 // the extension "pairs" this long after the code is shown
const MOCKUP_FRAME = 3 // three lines done, the fourth in progress (01-connect.png)
const DEMO_SYNC = 'sy_demo'
const DEMO_DEVICE: Device = { id: 'dv_demo', name: 'Chrome on MacBook', lastSeenAt: null }

type State = { start: Start; codeAt: number | null; syncStartedAt: number | null; firstFrame: number }
let state: State | null = null

function session(): State {
  const start = (demoFlags().connect ?? 'syncing') as Start
  if (!state || state.start !== start) {
    const paired = start !== 'new'
    state = { start, codeAt: null, syncStartedAt: paired ? Date.now() : null, firstFrame: paired ? MOCKUP_FRAME : 0 }
  }
  return state
}

/** The seven log lines from INTERACTIONS.md "01 Connect"; counts come from the demo data where it has them. */
async function script(): Promise<{ running: string; done: string }[]> {
  const data = await fetchRunway()
  const questions = data.notifications.needsYou.filter((n) => n.type === 'question').length
  return [
    { running: 'Connecting to canvas.wisc.edu…', done: 'Connected to canvas.wisc.edu' },
    { running: 'Finding your courses…', done: `Found your courses · ${data.classes.length} courses` },
    { running: 'Reading assignments and announcements…', done: 'Read assignments and announcements · 58 · 41' },
    { running: 'Reading STAT 301 syllabus… · 3 of 5', done: 'Read all 5 syllabi · 5 of 5' },
    { running: 'Finding dates in syllabi…', done: 'Found dates in syllabi · 9 dates' },
    { running: 'Building your first plan…', done: `Built your first plan · ${data.thisWeek.totalHours} h this week` },
    { running: 'Checking what needs your answer…', done: `One date needs your answer · ${questions} question` },
  ]
}

async function delay() {
  const ms = demoFlags().delayMs
  if (ms) await wait(ms)
}

/** Devices and the first sync, polled while the student waits for the extension to pair. */
export async function fetchConnectStatus(): Promise<ConnectStatus> {
  if (!DEMO) {
    const r = await api<DevicesResponse>('/extension/devices')
    return { devices: r.devices, syncId: r.devices.length ? (r.latestSyncId ?? null) : null }
  }
  await delay()
  const s = session()
  if (s.syncStartedAt === null && s.codeAt !== null && Date.now() - s.codeAt >= PAIR_AFTER_MS) {
    s.syncStartedAt = Date.now()
  }
  const paired = s.syncStartedAt !== null
  return { devices: paired ? [DEMO_DEVICE] : [], syncId: paired ? DEMO_SYNC : null }
}

/** POST /api/extension/pair-code. A new code replaces the old one. */
export async function createPairCode(): Promise<PairCodeResponse> {
  if (!DEMO) return api<PairCodeResponse>('/extension/pair-code', { method: 'POST' })
  await delay()
  if (demoFlags().fail === 'pair-code') throw new Error('demo: pair-code failed')
  const s = session()
  s.codeAt = Date.now()
  const letters = 'ABCDEFGHJKMNPQRSTUVWXYZ23456789'
  const pick = () => letters[Math.floor(Math.random() * letters.length)]
  const raw = Array.from({ length: 8 }, pick).join('')
  return { code: `${raw.slice(0, 4)}-${raw.slice(4)}`, expiresAt: new Date(s.codeAt + 10 * 60_000).toISOString() }
}

/** GET /api/sync/{syncId}: the log so far. */
export async function fetchSyncProgress(syncId: string): Promise<SyncProgress> {
  if (!DEMO) return api<SyncProgress>(`/sync/${seg(syncId)}`)
  await delay()
  const flags = demoFlags()
  if (flags.fail === 'progress') throw new Error('demo: progress failed')
  const s = session()
  const steps = await script()
  if (syncId !== DEMO_SYNC || s.syncStartedAt === null) throw new Error('not_found')
  if (s.start === 'done') return finished(steps)
  const elapsed = flags.syncFrozen ? 0 : Math.floor((Date.now() - s.syncStartedAt) / LINE_MS)
  const frame = s.firstFrame + elapsed
  if (s.start === 'failed' && frame >= MOCKUP_FRAME) {
    const lines = steps.slice(0, MOCKUP_FRAME).map((l): SyncLine => ({ text: l.done, done: true }))
    return { done: true, failed: true, progress: round(MOCKUP_FRAME / steps.length), headline: HEADLINE_FAILED, lines }
  }
  if (frame >= steps.length) return finished(steps)
  const lines = steps.slice(0, frame + 1).map((l, i): SyncLine => (i < frame ? { text: l.done, done: true } : { text: l.running, done: false }))
  // The bar counts the line in progress, so the mock-up frame (3 done, 1 running) reads 4 of 7.
  return { done: false, failed: false, progress: Math.min(round(lines.length / steps.length), 0.95), headline: HEADLINE_RUNNING, lines }
}

function finished(steps: { done: string }[]): SyncProgress {
  return { done: true, failed: false, progress: 1, headline: HEADLINE_DONE, lines: steps.map((l) => ({ text: l.done, done: true })) }
}

const round = (n: number) => Math.round(n * 100) / 100

/** Tests only: forget the in-memory session. */
export function resetConnectDemo() {
  state = null
}
