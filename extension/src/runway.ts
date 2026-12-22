// Calls to the Runway API (contract 3.2 "Pair behaviour" and `POST /api/ingest/sync`).
// `credentials: "omit"`: no cookie of any site goes to Runway; the device token is the only
// credential, sent as `Authorization: Bearer`. Payloads are JSON built by the crawler.

import type { FetchLike } from './canvas/http.ts'
import type { LightPayload } from './canvas/announcements.ts'
import type { SyncPayload } from './payload.ts'

export class RunwayError extends Error {
  readonly status: number | null
  readonly code: string
  constructor(status: number | null, code: string, message: string) {
    super(message)
    this.status = status
    this.code = code
  }
}

const LOCAL_HOSTS = new Set(['localhost', '127.0.0.1', '[::1]'])

/**
 * The Runway address as an origin (`https://runway.example.edu`, `http://localhost:5173`), or
 * null. Plain http is allowed only for this computer.
 */
export function normalizeRunwayBase(input: string): string | null {
  let url: URL
  try {
    url = new URL(input.trim())
  } catch {
    return null
  }
  if (url.username || url.password) return null
  if (url.protocol === 'https:') return url.origin
  if (url.protocol === 'http:' && LOCAL_HOSTS.has(url.hostname)) return url.origin
  return null
}

/** The Canvas host from what the student typed ("canvas.example.edu" or a full URL), or null. */
export function normalizeCanvasHost(input: string): string | null {
  const raw = input.trim()
  let host: string
  try {
    host = new URL(raw.includes('://') ? raw : `https://${raw}`).host.toLowerCase()
  } catch {
    return null
  }
  return /^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?)+$/.test(host) ? host : null
}

async function call(
  fetchImpl: FetchLike,
  base: string,
  path: string,
  init: { method: string; token?: string; body?: unknown },
): Promise<unknown> {
  const headers: Record<string, string> = { Accept: 'application/json' }
  if (init.body !== undefined) headers['Content-Type'] = 'application/json'
  if (init.token) headers.Authorization = `Bearer ${init.token}`
  let response: Response
  try {
    response = await fetchImpl(`${base}${path}`, {
      method: init.method,
      headers,
      body: init.body === undefined ? undefined : JSON.stringify(init.body),
      credentials: 'omit',
      cache: 'no-store',
    })
  } catch {
    throw new RunwayError(null, 'network', "Couldn't reach Runway. Check the address and try again.")
  }
  let data: unknown = null
  try {
    data = await response.json()
  } catch {
    data = null
  }
  if (!response.ok) {
    const error = (data as { error?: { code?: unknown; message?: unknown } } | null)?.error
    const code = typeof error?.code === 'string' ? error.code : `http_${response.status}`
    const message = typeof error?.message === 'string' ? error.message : 'Runway could not take that. Try again.'
    throw new RunwayError(response.status, code, message)
  }
  return data
}

export async function pair(fetchImpl: FetchLike, base: string, code: string, deviceName: string): Promise<string> {
  const data = await call(fetchImpl, base, '/api/extension/pair', {
    method: 'POST',
    body: { code, deviceName },
  })
  const token = (data as { deviceToken?: unknown } | null)?.deviceToken
  if (typeof token !== 'string' || token === '') throw new RunwayError(200, 'bad_response', 'Runway sent an odd answer. Try again.')
  return token
}

export async function sendSync(
  fetchImpl: FetchLike,
  base: string,
  token: string,
  payload: SyncPayload | LightPayload,
): Promise<{ syncId: string; status: string }> {
  const data = (await call(fetchImpl, base, '/api/ingest/sync', { method: 'POST', token, body: payload })) as {
    syncId?: unknown
    status?: unknown
  } | null
  return { syncId: String(data?.syncId ?? ''), status: String(data?.status ?? '') }
}

export interface FileMeta {
  courseId: number
  fileId: number
  displayName: string
  contentType: string | null
}

/**
 * One syllabus file's bytes to `POST /api/ingest/files` (the device token is the only credential;
 * the file's name goes in the query, never its Canvas download link).
 */
export async function sendFile(
  fetchImpl: FetchLike,
  base: string,
  token: string,
  file: FileMeta,
  bytes: Uint8Array,
  purpose: 'syllabus' | 'course' = 'syllabus',
): Promise<{ status: string; fileStatus: string }> {
  const query = new URLSearchParams({ courseId: String(file.courseId), fileId: String(file.fileId), name: file.displayName.slice(0, 300) })
  if (purpose === 'course') query.set('purpose', 'course')
  let response: Response
  try {
    response = await fetchImpl(`${base}/api/ingest/files?${query.toString()}`, {
      method: 'POST',
      headers: { Accept: 'application/json', Authorization: `Bearer ${token}`, 'Content-Type': file.contentType ?? 'application/octet-stream' },
      body: bytes as unknown as BodyInit,
      credentials: 'omit',
      cache: 'no-store',
    })
  } catch {
    throw new RunwayError(null, 'network', "Couldn't reach Runway. Check the address and try again.")
  }
  type FileAnswer = { status?: unknown; fileStatus?: unknown; error?: { code?: unknown } }
  let data = null as FileAnswer | null
  try {
    data = (await response.json()) as FileAnswer
  } catch {
    data = null
  }
  if (!response.ok) throw new RunwayError(response.status, typeof data?.error?.code === 'string' ? data.error.code : `http_${response.status}`, 'Runway could not take that file.')
  return { status: String(data?.status ?? ''), fileStatus: String(data?.fileStatus ?? '') }
}

export interface FileSettings {
  /** `syllabus`: only syllabus files (the default). `course_files`: the class's other files too. */
  canvasFiles: 'syllabus' | 'course_files'
  /** The largest file the student lets Runway download. */
  maxFileBytes: number
}

/** What the student lets the extension download (`GET /api/ingest/file-settings`). */
export async function fileSettings(fetchImpl: FetchLike, base: string, token: string): Promise<FileSettings> {
  const data = (await call(fetchImpl, base, '/api/ingest/file-settings', { method: 'GET', token })) as {
    canvasFiles?: unknown
    maxFileBytes?: unknown
  } | null
  const bytes = typeof data?.maxFileBytes === 'number' && data.maxFileBytes > 0 ? data.maxFileBytes : 0
  return { canvasFiles: data?.canvasFiles === 'course_files' && bytes > 0 ? 'course_files' : 'syllabus', maxFileBytes: bytes }
}

export interface DeviceStatus {
  deviceName: string
  syncState: 'syncing' | 'synced'
  lastSyncAt: string | null
}

export async function deviceStatus(fetchImpl: FetchLike, base: string, token: string): Promise<DeviceStatus> {
  const data = (await call(fetchImpl, base, '/api/extension/status', { method: 'GET', token })) as {
    device?: { name?: unknown }
    sync?: { state?: unknown; lastSyncAt?: unknown }
  } | null
  return {
    deviceName: String(data?.device?.name ?? ''),
    syncState: data?.sync?.state === 'syncing' ? 'syncing' : 'synced',
    lastSyncAt: typeof data?.sync?.lastSyncAt === 'string' ? data.sync.lastSyncAt : null,
  }
}

/** "Chrome on Mac", from the browser's own platform hint (no fingerprinting). */
export function deviceName(platform: string): string {
  const p = platform.toLowerCase()
  const os = p.includes('mac') ? 'Mac' : p.includes('win') ? 'Windows' : p.includes('cros') ? 'ChromeOS' : p.includes('linux') ? 'Linux' : 'this computer'
  return `Chrome on ${os}`
}
