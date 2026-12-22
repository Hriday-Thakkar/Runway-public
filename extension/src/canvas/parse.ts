// Pure functions from raw Canvas JSON to the payload v2 shapes (docs/canvas-ingest-spec.md
// sections 3 and 4). No network, no Chrome APIs: everything here is unit tested on recorded
// (synthetic) Canvas responses. Canvas text is copied verbatim and never interpreted.

import type {
  Announcement,
  AnnouncementLink,
  Assignment,
  AssignmentGroup,
  Attachment,
  CalendarEvent,
  Comment,
  Course,
  ExternalLink,
  OtherDate,
  PostedAtSource,
  StaffMember,
  Submission,
  VisibleTab,
} from '../payload.ts'
import { MAX_SMALL_LIST } from '../payload.ts'

// ----- loose readers for untrusted JSON ---------------------------------------------------------
export type Raw = Record<string, unknown>

export function obj(value: unknown): Raw {
  return value !== null && typeof value === 'object' && !Array.isArray(value) ? (value as Raw) : {}
}
export function list(value: unknown): unknown[] {
  return Array.isArray(value) ? value : []
}
export function str(value: unknown): string | null {
  return typeof value === 'string' ? value : null
}
/** A non-empty string, or null. */
export function text(value: unknown): string | null {
  return typeof value === 'string' && value.trim() !== '' ? value : null
}
/** A Canvas id: a positive safe integer (Canvas sends numbers unless asked for string ids). */
export function id(value: unknown): number | null {
  if (typeof value === 'number' && Number.isSafeInteger(value) && value >= 1) return value
  if (typeof value === 'string' && /^[1-9]\d{0,15}$/.test(value)) {
    const n = Number(value)
    return Number.isSafeInteger(n) ? n : null
  }
  return null
}
export function num(value: unknown): number | null {
  return typeof value === 'number' && Number.isFinite(value) ? value : null
}
/** A score, points or weight: finite and not negative, else null. */
export function nonNegative(value: unknown): number | null {
  const n = num(value)
  return n !== null && n >= 0 ? n : null
}
export function bool(value: unknown): boolean {
  return value === true
}
/** An ISO 8601 time with an offset (`Z` or `±hh:mm`), else null. Canvas sends `Z`. */
export function time(value: unknown): string | null {
  if (typeof value !== 'string') return null
  if (!/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(:\d{2}(\.\d+)?)?(Z|[+-]\d{2}:\d{2})$/.test(value)) return null
  return Number.isNaN(Date.parse(value)) ? null : value
}

function small<T>(items: T[]): T[] {
  return items.slice(0, MAX_SMALL_LIST)
}

// ----- dates ----------------------------------------------------------------------------------
/** The calendar date (YYYY-MM-DD) of an instant in a time zone; the zone falls back to UTC. */
export function localDate(instant: string, timeZone: string | null): string | null {
  const ms = Date.parse(instant)
  if (Number.isNaN(ms)) return null
  let zone = 'UTC'
  if (timeZone) {
    try {
      new Intl.DateTimeFormat('en-CA', { timeZone })
      zone = timeZone
    } catch {
      zone = 'UTC'
    }
  }
  return new Intl.DateTimeFormat('en-CA', {
    timeZone: zone,
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
  }).format(new Date(ms))
}

export interface TermWindow {
  start: string // ISO instant
  end: string
  source: 'term' | 'course' | 'assignments' | 'recent'
}

const DAY_MS = 86_400_000

/**
 * The window to ask for announcements and events in (spec 3.1): the term's dates, else the
 * course's own, else the earliest and latest assignment date, else the 120 days ending now.
 */
export function termWindow(course: Raw, assignmentDates: string[], now: Date): TermWindow {
  const term = obj(course.term)
  const termStart = time(term.start_at)
  const termEnd = time(term.end_at)
  if (termStart && termEnd) return { start: termStart, end: termEnd, source: 'term' }
  const courseStart = time(course.start_at)
  const courseEnd = time(course.end_at)
  if (courseStart && courseEnd) return { start: courseStart, end: courseEnd, source: 'course' }
  const sorted = assignmentDates.filter((d) => time(d) !== null).sort((a, b) => Date.parse(a) - Date.parse(b))
  if (sorted.length > 0) {
    return { start: sorted[0], end: sorted[sorted.length - 1], source: 'assignments' }
  }
  return {
    start: new Date(now.getTime() - 120 * DAY_MS).toISOString(),
    end: now.toISOString(),
    source: 'recent',
  }
}

// ----- courses --------------------------------------------------------------------------------
const ACADEMIC_TERM = /\b(fall|spring|summer|winter|autumn)\b.*\b(19|20)\d{2}\b|\b(19|20)\d{2}\b.*\b(fall|spring|summer|winter|autumn)\b/i

/** A course whose term (else the course itself) ended this long ago is a past course. */
export const ENDED_GRACE_DAYS = 14

/**
 * Why a course from the list is skipped, or null to keep it (spec 3.1). Reasons only, no names.
 * Canvas can keep a past course's enrollment "active" for years, so with `now` a course whose term
 * end (else the course's own end) is more than 14 days back is skipped as `term_ended`. A course
 * with neither date is kept: nothing says it is over.
 */
export function skipReason(course: Raw, now?: Date): string | null {
  if (id(course.id) === null) return 'no_id'
  if (course.access_restricted_by_date === true || text(course.name) === null) return 'restricted'
  if (text(course.course_code) === null) return 'no_code'
  if (course.workflow_state !== undefined && course.workflow_state !== 'available') return 'not_available'
  const enrollments = list(course.enrollments).map(obj)
  if (enrollments.length > 0 && !enrollments.some((e) => e.type === 'student' || e.type === 'StudentEnrollment')) {
    return 'not_student'
  }
  const termName = str(obj(course.term).name) ?? ''
  if (!ACADEMIC_TERM.test(termName)) return 'not_academic_term'
  if (now !== undefined) {
    const end = time(obj(course.term).end_at) ?? time(course.end_at)
    if (end !== null && now.getTime() - Date.parse(end) > ENDED_GRACE_DAYS * 86_400_000) return 'term_ended'
  }
  return null
}

export function visibleTabs(tabs: unknown): VisibleTab[] {
  return small(
    list(tabs)
      .map(obj)
      .filter((t) => text(t.label) !== null && t.hidden !== true)
      .map((t) => ({ label: str(t.label) as string, external: t.type === 'external' })),
  )
}

/** Teachers from the course object (role `teacher`), then users with teacher or TA enrollments. */
export function staffFrom(course: Raw, users: unknown[]): StaffMember[] {
  const byId = new Map<string, StaffMember>()
  for (const t of list(course.teachers).map(obj)) {
    const userId = id(t.id)
    if (userId === null) continue
    byId.set(String(userId), {
      id: String(userId),
      name: text(t.display_name) ?? text(t.name),
      role: 'teacher',
      roleLabel: null,
    })
  }
  for (const u of users.map(obj)) {
    const userId = id(u.id)
    if (userId === null) continue
    for (const e of list(u.enrollments).map(obj)) {
      const role = e.type === 'TeacherEnrollment' ? 'teacher' : e.type === 'TaEnrollment' ? 'ta' : null
      if (role === null) continue
      const key = String(userId)
      const known = byId.get(key)
      // A teacher listed by the course stays a teacher; the enrollment adds the custom role name.
      byId.set(key, {
        id: key,
        name: known?.name ?? text(u.name) ?? text(u.short_name),
        role: known?.role === 'teacher' ? 'teacher' : role,
        roleLabel: text(e.role) ?? known?.roleLabel ?? null,
      })
    }
  }
  return small([...byId.values()])
}

export interface CourseExtras {
  window: TermWindow
  score: number | null
  grade: string | null
  syllabusBody: string | null
  tabs: VisibleTab[]
  staff: StaffMember[]
  externalLinks: ExternalLink[]
}

export function toCourse(course: Raw, extras: CourseExtras): Course {
  const zone = text(course.time_zone)
  const teachers = list(course.teachers).map(obj)
  const weights = course.apply_assignment_group_weights
  return {
    id: id(course.id) as number,
    name: str(course.name) as string,
    code: text(course.course_code),
    term: text(obj(course.term).name),
    timeZone: zone,
    termStart: localDate(extras.window.start, zone),
    termEnd: localDate(extras.window.end, zone),
    termSource: extras.window.source,
    applyAssignmentGroupWeights: typeof weights === 'boolean' ? weights : null,
    canvasCurrentScore: extras.score,
    canvasCurrentGrade: extras.grade,
    syllabusBody: extras.syllabusBody,
    instructorName: teachers.length > 0 ? text(teachers[0].display_name) : null,
    visibleTabs: extras.tabs,
    staff: extras.staff,
    externalLinks: small(extras.externalLinks),
    documents: [],
  }
}

/** The student's own current score and grade from `enrollments?user_id=self`, else the course list. */
export function enrollmentGrade(enrollments: unknown[], course: Raw): { score: number | null; grade: string | null } {
  for (const e of enrollments.map(obj)) {
    if (e.type !== 'StudentEnrollment' && e.type !== 'student') continue
    const grades = obj(e.grades)
    return { score: nonNegative(grades.current_score), grade: text(grades.current_grade) }
  }
  for (const e of list(course.enrollments).map(obj)) {
    if (e.type !== 'student' && e.type !== 'StudentEnrollment') continue
    return {
      score: nonNegative(e.computed_current_score),
      grade: text(e.computed_current_grade),
    }
  }
  return { score: null, grade: null }
}

// ----- grades ---------------------------------------------------------------------------------
export function toGroup(courseId: number, group: Raw): AssignmentGroup | null {
  const groupId = id(group.id)
  const name = text(group.name)
  if (groupId === null || name === null) return null
  const rules = obj(group.rules)
  const hasRules = Object.keys(rules).length > 0
  return {
    courseId,
    id: groupId,
    name,
    weight: nonNegative(group.group_weight) ?? 0,
    rules: hasRules
      ? {
          dropLowest: countOrNull(rules.drop_lowest),
          dropHighest: countOrNull(rules.drop_highest),
          neverDrop: small(list(rules.never_drop).map(id).filter((n): n is number => n !== null)),
        }
      : null,
  }
}

function countOrNull(value: unknown): number | null {
  return typeof value === 'number' && Number.isSafeInteger(value) && value >= 0 ? value : null
}

export function toAssignment(courseId: number, a: Raw): Assignment | null {
  const assignmentId = id(a.id)
  const name = text(a.name)
  if (assignmentId === null || name === null) return null
  const dates = list(a.all_dates).map(obj)
  const base = dates.find((d) => d.base === true)
  const otherDates: OtherDate[] = dates
    .filter((d) => d !== base)
    .map((d) => ({
      title: text(d.title),
      dueAt: time(d.due_at),
      unlockAt: time(d.unlock_at),
      lockAt: time(d.lock_at),
    }))
  return {
    courseId,
    id: assignmentId,
    name,
    dueAt: time(base ? base.due_at : a.due_at),
    pointsPossible: nonNegative(a.points_possible),
    groupId: id(a.assignment_group_id),
    unlockAt: time(base ? base.unlock_at : a.unlock_at),
    lockAt: time(base ? base.lock_at : a.lock_at),
    otherDates: small(otherDates),
    omitFromFinalGrade: bool(a.omit_from_final_grade),
    submissionTypes: small(list(a.submission_types).map(text).filter((s): s is string => s !== null)),
    isQuiz: bool(a.is_quiz_assignment) || list(a.submission_types).includes('online_quiz'),
    htmlUrl: text(a.html_url),
  }
}

/** The class mean in points, when the instructor shows score statistics (UNVERIFIED per course). */
export function classMean(a: Raw): number | null {
  return nonNegative(obj(a.score_statistics).mean)
}

export function toSubmission(s: Raw, means: Map<number, number | null>): Submission | null {
  const assignmentId = id(s.assignment_id)
  if (assignmentId === null) return null
  const comments: Comment[] = list(s.submission_comments)
    .map(obj)
    .filter((c) => typeof c.comment === 'string')
    .map((c) => ({ author: text(c.author_name), text: c.comment as string }))
  return {
    assignmentId,
    score: nonNegative(s.score),
    submittedAt: time(s.submitted_at),
    gradedAt: time(s.graded_at),
    classMean: means.get(assignmentId) ?? null,
    comments: small(comments),
  }
}

// ----- announcements and events -----------------------------------------------------------------
export function postedAt(a: Raw): { at: string; source: PostedAtSource } | null {
  const order: PostedAtSource[] = ['posted_at', 'delayed_post_at', 'created_at']
  for (const source of order) {
    const at = time(a[source])
    if (at) return { at, source }
  }
  return null
}

/** Announcement or null with the reason it was dropped (no time to place it, or no id). */
export function toAnnouncement(
  courseId: number,
  a: Raw,
  canvasHost: string,
): { announcement: Announcement | null; reason: string | null } {
  const announcementId = id(a.id)
  if (announcementId === null) return { announcement: null, reason: 'no_id' }
  const posted = postedAt(a)
  if (posted === null) return { announcement: null, reason: 'no_posted_at' }
  const author = obj(a.author)
  const authorId = id(author.id)
  const body = str(a.message) ?? ''
  const attachments: Attachment[] = list(a.attachments)
    .map(obj)
    .filter((f) => id(f.id) !== null && text(f.display_name) !== null)
    .map((f) => ({
      id: String(id(f.id)),
      displayName: str(f.display_name) as string,
      contentType: text(f['content-type']) ?? text(f.content_type),
    }))
  return {
    announcement: {
      courseId,
      id: announcementId,
      title: str(a.title) ?? '',
      postedAt: posted.at,
      postedAtSource: posted.source,
      createdAt: time(a.created_at),
      delayedPostAt: time(a.delayed_post_at),
      authorId: authorId === null ? null : String(authorId),
      authorName: authorId === null ? null : (text(author.display_name) ?? text(a.user_name)),
      isSectionSpecific: bool(a.is_section_specific),
      attachments: small(attachments),
      hasImages: /<img\b/i.test(body),
      links: small(externalHrefs(body, canvasHost).map(({ url, kind }) => ({ url, kind }) as AnnouncementLink)),
      body,
    },
    reason: null,
  }
}

export function toCalendarEvent(courseId: number, e: Raw): CalendarEvent | null {
  const eventId = id(e.id)
  if (eventId === null) return null
  return {
    courseId,
    id: eventId,
    title: str(e.title) ?? '',
    startAt: time(e.start_at),
    endAt: time(e.end_at),
    allDay: bool(e.all_day),
    locationName: text(e.location_name),
  }
}

// ----- links in HTML (no DOM in a service worker: a careful regex over attributes) ---------------
const HREF_RE = /<a\b[^>]*?\bhref\s*=\s*("([^"]*)"|'([^']*)')[^>]*>([\s\S]*?)<\/a>/gi
const API_ENDPOINT_RE = /\bdata-api-endpoint\s*=\s*("([^"]*)"|'([^']*)')/i

export interface HtmlLink {
  href: string // absolute URL
  label: string | null
  apiEndpoint: string | null
}

export function decodeEntities(value: string): string {
  return value
    .replace(/&nbsp;/g, ' ')
    .replace(/&lt;/g, '<')
    .replace(/&gt;/g, '>')
    .replace(/&quot;/g, '"')
    .replace(/&#39;|&apos;/g, "'")
    .replace(/&#(\d+);/g, (_, n: string) => safeChar(Number(n)))
    .replace(/&#x([0-9a-f]+);/gi, (_, n: string) => safeChar(Number.parseInt(n, 16)))
    .replace(/&amp;/g, '&')
}

function safeChar(code: number): string {
  return code > 0 && code <= 0x10ffff ? String.fromCodePoint(code) : ''
}

/** Plain text from HTML: tags dropped, block ends as line breaks, entities decoded. */
export function htmlToText(html: string): string {
  return decodeEntities(
    html
      .replace(/<(script|style)\b[\s\S]*?<\/\1>/gi, '')
      .replace(/<br\s*\/?>/gi, '\n')
      // a table cell ends with a space, so a grade table's "A" and "93" do not run together ("A93")
      .replace(/<\/(td|th)>/gi, ' ')
      .replace(/<\/(p|div|li|h[1-6]|tr|table|ul|ol|blockquote|pre)>/gi, '\n')
      .replace(/<[^>]+>/g, ''),
  )
    .replace(/[ \t\f\v]+/g, ' ')
    .replace(/ *\n */g, '\n')
    .replace(/\n{3,}/g, '\n\n')
    .trim()
}

/** Every `<a href>` in an HTML body, made absolute against the Canvas host. */
export function htmlLinks(html: string, canvasHost: string): HtmlLink[] {
  const links: HtmlLink[] = []
  for (const match of html.matchAll(HREF_RE)) {
    const raw = decodeEntities(match[2] ?? match[3] ?? '').trim()
    let href: string
    try {
      href = new URL(raw, `https://${canvasHost}/`).toString()
    } catch {
      continue
    }
    if (!/^https?:/.test(href)) continue
    const api = match[0].match(API_ENDPOINT_RE)
    const label = htmlToText(match[4] ?? '')
    links.push({
      href,
      label: label === '' ? null : label,
      apiEndpoint: api ? decodeEntities(api[2] ?? api[3] ?? '') : null,
    })
  }
  return links
}

export function linkKind(url: URL): string {
  if (url.host === 'docs.google.com' || url.host === 'drive.google.com') return 'google_doc'
  if (/(^|\.)youtube\.com$|^youtu\.be$/.test(url.host)) return 'video'
  if (/(^|\.)piazza\.com$|(^|\.)gradescope\.com$/.test(url.host)) return 'course_tool'
  return 'course_site'
}

/** Links that leave Canvas: recorded, never fetched (spec 3.3 step 6). */
export function externalHrefs(html: string, canvasHost: string): Array<{ url: string; kind: string; label: string | null }> {
  const seen = new Set<string>()
  const out: Array<{ url: string; kind: string; label: string | null }> = []
  for (const link of htmlLinks(html, canvasHost)) {
    const url = new URL(link.href)
    if (url.host === canvasHost || seen.has(link.href) || link.href.length > 2_048) continue
    seen.add(link.href)
    out.push({ url: link.href, kind: linkKind(url), label: link.label })
  }
  return out
}

/** Canvas page slug and file id targets inside a course's HTML (same host only). */
export function canvasTargets(html: string, canvasHost: string): Array<{ kind: 'page' | 'file'; key: string; label: string | null }> {
  const out: Array<{ kind: 'page' | 'file'; key: string; label: string | null }> = []
  for (const link of htmlLinks(html, canvasHost)) {
    const url = new URL(link.href)
    if (url.host !== canvasHost) continue
    const target = link.apiEndpoint ? new URL(link.apiEndpoint, `https://${canvasHost}/`).pathname : url.pathname
    const file = target.match(/\/files\/(\d+)/)
    if (file) {
      out.push({ kind: 'file', key: file[1], label: link.label })
      continue
    }
    const page = target.match(/\/courses\/\d+\/pages\/([^/?#]+)/)
    if (page) out.push({ kind: 'page', key: decodeURIComponent(page[1]), label: link.label })
  }
  return out
}
