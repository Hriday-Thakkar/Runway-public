// The 15-minute announcement check (docs/api-contract.md 3.2 "Announcement check";
// docs/task-briefs/arnav-c5-announcement-check.md). One GET for all courses, else one per course;
// the last 14 days; each announcement sent in full. Builds the light payload: canvasHost,
// capturedAt, courses [{id, name}], announcements, and sourceErrors only when something failed.

import type { Announcement, SourceError } from '../payload.ts'
import { MAX_BODY, MAX_NAME } from '../payload.ts'
import { CanvasError, RateLimited, SignedOut, type CanvasClient } from './http.ts'
import { id, obj, str, toAnnouncement } from './parse.ts'

export const CHECK_WINDOW_DAYS = 14
const DAY_MS = 86_400_000

export interface CheckCourse {
  id: number
  name: string
}

export interface LightPayload {
  canvasHost: string
  capturedAt: string
  courses: CheckCourse[]
  announcements: Announcement[]
  sourceErrors?: SourceError[]
}

export interface CheckResult {
  /** null when nothing can be posted (every request failed). */
  payload: LightPayload | null
  requests: number
  combined: boolean // true when the one-request form worked
}

function failure(courseId: number | null, error: unknown): SourceError {
  return {
    courseId,
    source: 'announcements',
    status: error instanceof CanvasError ? error.status : null,
    reason: error instanceof CanvasError ? error.reason : 'error',
  }
}

/**
 * Read the last 14 days of announcements for the given courses. A signed-out session throws
 * `SignedOut` (the caller posts nothing). Never returns a payload with an empty list caused by a
 * failure: if every request failed, `payload` is null.
 */
export async function checkAnnouncements(client: CanvasClient, courses: CheckCourse[], now: Date): Promise<CheckResult> {
  const start = new Date(now.getTime() - CHECK_WINDOW_DAYS * DAY_MS).toISOString()
  const end = new Date(now.getTime() + DAY_MS).toISOString()
  const known = new Map(courses.map((c) => [c.id, c]))
  const errors: SourceError[] = []
  const announcements: Announcement[] = []
  const readFine = new Set<number>()
  const before = client.requests
  let combined = false

  const list = (codes: string[]) =>
    client.getAll('/api/v1/announcements', { 'context_codes[]': codes, start_date: start, end_date: end })

  const keep = (courseId: number, raw: unknown) => {
    const { announcement, reason } = toAnnouncement(courseId, obj(raw), client.host)
    if (announcement === null) {
      errors.push({ courseId, source: 'announcements', status: null, reason })
    } else if (announcement.title.length > MAX_NAME || announcement.body.length > MAX_BODY) {
      // Over the backend's limit: it would reject the whole check. Never truncate (the verifier
      // compares quotes with the raw text); leave it out and say so.
      errors.push({ courseId, source: 'announcements', status: null, reason: 'too_large' })
    } else {
      announcements.push(announcement)
    }
  }

  if (courses.length === 0) return { payload: null, requests: 0, combined: false }

  // 1. One request for every course. Each item says which course it belongs to (`context_code`).
  if (courses.length > 1) {
    try {
      const items = (await list(courses.map((c) => `course_${c.id}`))).map(obj)
      const owners = items.map((a) => id((str(a.context_code) ?? '').replace(/^course_/, '')))
      if (owners.every((o) => o !== null && known.has(o))) {
        items.forEach((a, i) => keep(owners[i] as number, a))
        for (const c of courses) readFine.add(c.id)
        combined = true
      }
    } catch (error) {
      if (error instanceof SignedOut || error instanceof RateLimited) throw error
      // Not supported here (or failed): fall back to one request per course.
    }
  }

  // 2. One request per course (also the path for a single course).
  if (!combined) {
    for (const course of courses) {
      try {
        for (const a of await list([`course_${course.id}`])) keep(course.id, a)
        readFine.add(course.id)
      } catch (error) {
        if (error instanceof SignedOut) throw error
        errors.push(failure(course.id, error))
        if (error instanceof RateLimited) break
      }
    }
  }

  const requests = client.requests - before
  if (readFine.size === 0) return { payload: null, requests, combined }

  // Courses whose read failed are still listed (their sourceErrors entry needs the course), but
  // nothing about them changes on the server: no announcement is sent for them and nothing is
  // ever deleted.
  const payload: LightPayload = {
    canvasHost: client.host,
    capturedAt: now.toISOString(),
    courses: courses.map(({ id: courseId, name }) => ({ id: courseId, name })),
    announcements,
  }
  if (errors.length > 0) payload.sourceErrors = errors
  return { payload, requests, combined }
}
