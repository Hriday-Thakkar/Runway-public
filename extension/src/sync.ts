// Pairing and syncing, with Chrome passed in (storage, fetch, clock) so it is unit tested without a
// browser. `background.ts` wires it to alarms, tab events and the popup.

import { checkAnnouncements, type CheckCourse } from './canvas/announcements.ts'
import { createCanvasClient, SignedOut, type FetchLike } from './canvas/http.ts'
import { crawl, MAX_SYLLABUS_FILE_BYTES, type CrawlSummary, type PendingFile } from './canvas/crawl.ts'
import { deviceName, fileSettings, normalizeCanvasHost, normalizeRunwayBase, pair, RunwayError, sendFile, sendSync } from './runway.ts'

export type Phase = 'unpaired' | 'idle' | 'syncing' | 'signed_out' | 'needs_access' | 'error'

export interface Status {
  phase: Phase
  lastSyncAt: string | null // when the last successful sync was sent
  lastSyncId: string | null
  lastAttemptAt: string | null
  summary: CrawlSummary | null
  message: string | null // a short, plain sentence for the popup; never Canvas text
  lastCheckAt: string | null // when the last announcement check was posted
}

export interface Saved {
  runwayBase: string | null
  canvasHost: string | null
  deviceToken: string | null
  /** The courses the last full sync sent; the announcement check reads these. */
  courses: CheckCourse[]
  /** Syllabus files already sent, by `courseId:fileId`, with the size and date they had then. */
  uploadedFiles?: Record<string, string>
  status: Status
}

export interface Store {
  get(): Promise<Saved>
  set(patch: Partial<Saved>): Promise<void>
}

export interface Deps {
  fetch: FetchLike
  store: Store
  now: () => Date
  /** The browser's IANA zone, used when Canvas gives a course none. */
  timeZone?: string | null
  /**
   * Whether Chrome lets this extension read the Canvas host (the optional host permission the
   * popup asks for). Missing in tests that do not care; then reading is assumed allowed.
   */
  canRead?: (canvasHost: string) => Promise<boolean>
}

export const needsAccessMessage = (host: string) => `Allow Runway to read ${host} so it can sync your classes.`

export const SYNC_EVERY_MINUTES = 30
export const CHECK_EVERY_MINUTES = 15
export const CANVAS_OPEN_MIN_GAP_MS = 10 * 60_000
export const SIGNED_OUT_RETRY_MS = 60_000

export const EMPTY_STATUS: Status = {
  phase: 'unpaired',
  lastSyncAt: null,
  lastSyncId: null,
  lastAttemptAt: null,
  summary: null,
  message: null,
  lastCheckAt: null,
}

// One piece of Canvas work at a time (the brief: one request in flight).
let running: { kind: 'sync' | 'check'; done: Promise<Status> } | null = null

function start(kind: 'sync' | 'check', work: () => Promise<Status>): Promise<Status> {
  const done = work().finally(() => {
    if (running?.done === done) running = null
  })
  running = { kind, done }
  return done
}

/**
 * The full sync. A second call while one runs gets the same result; a call while an announcement
 * check runs waits for the check, then syncs.
 */
export function runSync(deps: Deps): Promise<Status> {
  if (running?.kind === 'sync') return running.done
  if (running?.kind === 'check') {
    const check = running.done
    return start('sync', () => check.catch(() => null).then(() => syncOnce(deps)))
  }
  return start('sync', () => syncOnce(deps))
}

export type CheckOutcome = 'posted' | 'skipped_busy' | 'skipped_unpaired' | 'skipped_no_courses' | 'signed_out' | 'nothing_read' | 'network' | 'unpaired' | 'refused' | 'needs_access'

/**
 * The 15-minute announcement check. Never runs beside a sync or another check. Posts nothing
 * when Canvas is signed out, when every read failed, or when Runway cannot be reached (it waits
 * for the next alarm; no retry loop).
 */
export async function runCheck(deps: Deps): Promise<CheckOutcome> {
  if (running !== null) return 'skipped_busy'
  let outcome: CheckOutcome = 'skipped_unpaired'
  await start('check', async () => {
    outcome = await checkOnce(deps)
    return (await deps.store.get()).status
  })
  return outcome
}

async function checkOnce({ fetch, store, now, canRead }: Deps): Promise<CheckOutcome> {
  const saved = await store.get()
  if (!saved.deviceToken || !saved.runwayBase || !saved.canvasHost) return 'skipped_unpaired'
  if (canRead && !(await canRead(saved.canvasHost))) {
    await store.set({ status: { ...saved.status, phase: 'needs_access', message: needsAccessMessage(saved.canvasHost) } })
    return 'needs_access'
  }
  if (saved.courses.length === 0) return 'skipped_no_courses' // the first full sync has not run
  let result
  try {
    result = await checkAnnouncements(createCanvasClient(saved.canvasHost, fetch), saved.courses, now())
  } catch (error) {
    if (error instanceof SignedOut) {
      await store.set({ status: { ...saved.status, phase: 'signed_out', message: `Log into ${saved.canvasHost} so Runway can read your classes.` } })
      return 'signed_out'
    }
    return 'nothing_read'
  }
  if (result.payload === null) return 'nothing_read'
  try {
    await sendSync(fetch, saved.runwayBase, saved.deviceToken, result.payload)
  } catch (error) {
    if (error instanceof RunwayError && error.status === 401) {
      await store.set({
        deviceToken: null,
        status: { ...saved.status, phase: 'unpaired', message: 'This browser was disconnected from Runway. Pair it again.' },
      })
      return 'unpaired'
    }
    return error instanceof RunwayError && error.status !== null ? 'refused' : 'network'
  }
  const fresh = await store.get() // keep anything written meanwhile
  const cleared = fresh.status.phase === 'signed_out' || fresh.status.phase === 'needs_access'
  const phase = cleared ? 'idle' : fresh.status.phase
  const message = cleared ? null : fresh.status.message
  await store.set({ status: { ...fresh.status, phase, message, lastCheckAt: now().toISOString() } })
  return 'posted'
}

async function syncOnce({ fetch, store, now, timeZone, canRead }: Deps): Promise<Status> {
  const saved = await store.get()
  if (!saved.deviceToken || !saved.runwayBase || !saved.canvasHost) {
    const status = { ...saved.status, phase: 'unpaired' as const }
    await store.set({ status })
    return status
  }
  // Without the Canvas permission every read would fail as a network error: say what is missing
  // instead, read nothing and send nothing. Granting it starts a sync (background.ts).
  if (canRead && !(await canRead(saved.canvasHost))) {
    const status: Status = { ...saved.status, phase: 'needs_access', message: needsAccessMessage(saved.canvasHost) }
    await store.set({ status })
    return status
  }
  const startedAt = now().toISOString()
  await store.set({ status: { ...saved.status, phase: 'syncing', lastAttemptAt: startedAt, message: null } })

  const finish = async (patch: Partial<Status>, extra: Partial<Saved> = {}): Promise<Status> => {
    const status: Status = { ...saved.status, lastAttemptAt: startedAt, ...patch } as Status
    await store.set({ ...extra, status })
    return status
  }

  let result
  try {
    result = await crawl(createCanvasClient(saved.canvasHost, fetch), { now: now(), defaultTimeZone: timeZone ?? null })
  } catch (error) {
    if (error instanceof SignedOut) {
      return finish({ phase: 'signed_out', message: `Log into ${saved.canvasHost} so Runway can read your classes.` })
    }
    return finish({ phase: 'error', message: "Couldn't read Canvas. Runway will try again soon." })
  }

  try {
    const sent = await sendSync(fetch, saved.runwayBase, saved.deviceToken, result.payload)
    // The syllabus files go after the sync (best effort): a large PDF never holds the sync up, and a
    // file that cannot be fetched or sent is simply tried again at the next sync.
    const uploadedFiles = await uploadSyllabusFiles(
      createCanvasClient(saved.canvasHost, fetch),
      fetch,
      saved.runwayBase,
      saved.deviceToken,
      result.syllabusFiles,
      saved.uploadedFiles ?? {},
    )
    // Course files only when the student allowed them in Runway's settings, within their size limit.
    const allFiles = await uploadCourseFiles(
      createCanvasClient(saved.canvasHost, fetch),
      fetch,
      saved.runwayBase,
      saved.deviceToken,
      result.courseFiles,
      uploadedFiles,
    )
    return finish(
      {
        phase: 'idle',
        lastSyncAt: now().toISOString(),
        lastSyncId: sent.syncId || null,
        summary: result.summary,
        message: null,
      },
      // The announcement check reads exactly the courses this sync sent.
      { courses: result.payload.courses.map((c) => ({ id: c.id, name: c.name })), uploadedFiles: allFiles },
    )
  } catch (error) {
    if (error instanceof RunwayError && error.status === 401) {
      // The device was removed in Runway (or the token is no longer valid): forget it.
      return finish(
        { phase: 'unpaired', message: 'This browser was disconnected from Runway. Pair it again.' },
        { deviceToken: null },
      )
    }
    const detail = error instanceof RunwayError && error.code === 'validation_failed'
      ? "Runway couldn't accept this sync. It will try again later."
      : "Couldn't reach Runway. It will try again soon."
    return finish({ phase: 'error', summary: result.summary, message: detail })
  }
}

export interface PairInput {
  code: string
  runwayBase: string
  canvasHost: string
  platform: string
}

/** Pair with a code from Runway's Connect page. The caller starts the first sync. */
export async function pairDevice(deps: Deps, input: PairInput): Promise<Status> {
  const base = normalizeRunwayBase(input.runwayBase)
  const host = normalizeCanvasHost(input.canvasHost)
  if (base === null) throw new RunwayError(null, 'bad_runway_address', 'Enter the Runway address, for example http://localhost:5173.')
  if (host === null) throw new RunwayError(null, 'bad_canvas_address', 'Enter your Canvas address, for example canvas.wisc.edu.')
  const code = input.code.trim()
  if (code === '') throw new RunwayError(null, 'no_code', 'Type the code from the Connect page in Runway.')
  const token = await pair(deps.fetch, base, code, deviceName(input.platform))
  const status: Status = { ...EMPTY_STATUS, phase: 'idle' }
  await deps.store.set({ runwayBase: base, canvasHost: host, deviceToken: token, courses: [], status })
  return status
}

export async function unpair(store: Store): Promise<Status> {
  const status: Status = { ...EMPTY_STATUS, message: null }
  await store.set({ deviceToken: null, courses: [], status })
  return status
}

/**
 * Opening Canvas syncs, but not more than once every ten minutes; after a signed-out attempt, once
 * a minute, so signing in to Canvas is picked up quickly.
 */
export function shouldSyncOnCanvasOpen(status: Status, now: Date): boolean {
  if (status.phase === 'unpaired' || status.phase === 'syncing' || status.phase === 'needs_access') return false
  if (status.lastAttemptAt === null) return true
  const gap = status.phase === 'signed_out' ? SIGNED_OUT_RETRY_MS : CANVAS_OPEN_MIN_GAP_MS
  return now.getTime() - Date.parse(status.lastAttemptAt) >= gap
}


export const MAX_SYLLABUS_UPLOADS_PER_SYNC = 8

/** Whether the bytes are the kind of file the name says: a login page is not a PDF. */
export function bytesMatchName(name: string, bytes: Uint8Array): boolean {
  const head = (n: number) => Array.from(bytes.slice(0, n))
  const is = (...codes: number[]) => codes.every((c, i) => head(codes.length)[i] === c)
  if (/\.pdf$/i.test(name)) return is(0x25, 0x50, 0x44, 0x46) // %PDF
  if (/\.docx$/i.test(name)) return is(0x50, 0x4b, 0x03, 0x04) // PK
  return bytes.length >= 20
}

/**
 * Download each syllabus file once (GET, the student's own Canvas session) and send its bytes to
 * Runway. A file already sent (same size and date) is skipped. Returns the updated record of what
 * was sent. Never throws: a failure for one file leaves it unrecorded, so the next sync tries again.
 */
export async function uploadSyllabusFiles(
  canvas: ReturnType<typeof createCanvasClient>,
  fetch: FetchLike,
  runwayBase: string,
  token: string,
  files: PendingFile[],
  sent: Record<string, string>,
  options: { purpose?: 'syllabus' | 'course'; maxBytes?: number; perSync?: number } = {},
): Promise<Record<string, string>> {
  const record = { ...sent }
  const purpose = options.purpose ?? 'syllabus'
  const maxBytes = Math.min(options.maxBytes ?? MAX_SYLLABUS_FILE_BYTES, MAX_SYLLABUS_FILE_BYTES)
  const perSync = options.perSync ?? MAX_SYLLABUS_UPLOADS_PER_SYNC
  let tried = 0
  for (const file of files) {
    if (tried >= perSync) break
    if (file.size !== null && file.size > maxBytes) continue
    const key = `${purpose === 'course' ? 'course:' : ''}${file.courseId}:${file.fileId}`
    const version = `${file.size ?? ''}:${file.updatedAt ?? ''}`
    if (record[key] === version) continue
    tried += 1
    try {
      const bytes = await canvas.getBytes(file.downloadUrl, maxBytes)
      if (!bytesMatchName(file.displayName, bytes)) continue
      await sendFile(fetch, runwayBase, token, file, bytes, purpose)
      record[key] = version
    } catch (error) {
      if (error instanceof RunwayError && error.status === 401) break // the device is gone: stop
      // anything else: leave it for the next sync
    }
  }
  return record
}

/** Course files sent per sync: a few each time, so the classes fill in over several syncs. */
export const MAX_COURSE_UPLOADS_PER_SYNC = 12

/** One file from each class in turn, so every class gets files at the first sync, not only the first class. */
export function takeTurns(files: PendingFile[]): PendingFile[] {
  const byCourse = new Map<number, PendingFile[]>()
  for (const f of files) byCourse.set(f.courseId, [...(byCourse.get(f.courseId) ?? []), f])
  const queues = [...byCourse.values()]
  const out: PendingFile[] = []
  for (let i = 0; out.length < files.length; i++) for (const q of queues) if (i < q.length) out.push(q[i])
  return out
}

/**
 * The class's other files, only when the student allowed course files in Runway's settings
 * (`GET /api/ingest/file-settings`), and only within their size limit. If the settings can't be
 * read, nothing is downloaded. Never throws.
 */
export async function uploadCourseFiles(
  canvas: ReturnType<typeof createCanvasClient>,
  fetch: FetchLike,
  runwayBase: string,
  token: string,
  files: PendingFile[],
  sent: Record<string, string>,
): Promise<Record<string, string>> {
  if (files.length === 0) return sent
  let allowed
  try {
    allowed = await fileSettings(fetch, runwayBase, token)
  } catch {
    return sent
  }
  if (allowed.canvasFiles !== 'course_files') return sent
  // Files already sent are skipped without counting, so each sync moves on to the next ones.
  const waiting = takeTurns(files.filter((f) => sent[`course:${f.courseId}:${f.fileId}`] === undefined))
  const changed = files.filter((f) => sent[`course:${f.courseId}:${f.fileId}`] !== undefined)
  return uploadSyllabusFiles(canvas, fetch, runwayBase, token, [...waiting, ...changed], sent, {
    purpose: 'course',
    maxBytes: allowed.maxFileBytes,
    perSync: MAX_COURSE_UPLOADS_PER_SYNC,
  })
}
