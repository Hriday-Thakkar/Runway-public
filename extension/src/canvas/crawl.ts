// One read of the student's Canvas into a sync payload (docs/canvas-ingest-spec.md section 3).
// - Course list first; a signed-out session stops everything (nothing is sent).
// - Per course, each source is read on its own: a failure becomes a `sourceErrors` entry and the
//   rest is still sent. Rate limiting stops further reads; what was read is still sent.
// - Documents: syllabus links and module items, syllabus candidates first, within budgets; pages
//   that link each other are read once (visited set) and links are followed at most two hops.
// - File bytes are not read here (spec 3.6 sends them separately; P2): files are listed with their
//   metadata only.

import type {
  Announcement,
  Assignment,
  AssignmentGroup,
  CalendarEvent,
  Course,
  CourseDocument,
  CourseFile,
  ExternalLink,
  SourceError,
  Submission,
  SyncPayload,
} from '../payload.ts'
import { MAX_COURSES, MAX_DOCUMENT_TEXT } from '../payload.ts'
import { CanvasError, RateLimited, SignedOut, type CanvasClient } from './http.ts'
import { hasAny, moduleItems, itemsCountShort, purposeOf, readingOrder, SYLLABUS_WORDS } from './modules.ts'
import {
  canvasTargets,
  classMean,
  enrollmentGrade,
  externalHrefs,
  htmlToText,
  id,
  linkKind,
  nonNegative,
  obj,
  skipReason,
  staffFrom,
  str,
  termWindow,
  text,
  toAnnouncement,
  toAssignment,
  toCalendarEvent,
  toCourse,
  toGroup,
  toSubmission,
  visibleTabs,
  type Raw,
} from './parse.ts'
import { enforceLimits } from './limits.ts'

export const MAX_DOCUMENTS_PER_COURSE = 60
export const MAX_FILES_PER_COURSE = 30
export const MAX_LINK_DEPTH = 2
/** What to search a course's Pages and Files for (Canvas matches a part of the title or name). */
export const DISCOVERY_TERMS = ['syllabus', 'grading', 'course info']
const ANNOUNCEMENT_GRACE_DAYS = 30

export interface CrawlOptions {
  now?: Date
  maxDocumentsPerCourse?: number
  maxFilesPerCourse?: number
  /** IANA zone used when Canvas gives a course none (the browser's own zone). */
  defaultTimeZone?: string | null
}

export interface CrawlSummary {
  courses: number
  skipped: number
  assignments: number
  announcements: number
  documents: number
  sourceErrors: number
  requests: number
  rateLimited: boolean
}

/** A syllabus file worth downloading after the sync (its `downloadUrl` never leaves the extension). */
export interface PendingFile {
  courseId: number
  fileId: number
  displayName: string
  contentType: string | null
  size: number | null
  updatedAt: string | null
  downloadUrl: string
}

export interface CrawlResult {
  payload: SyncPayload
  summary: CrawlSummary
  /** At most two per class: the PDF first, then a Word file, then a page or text file. */
  syllabusFiles: PendingFile[]
  /**
   * The class's other readable files (PDF, Word, text) within the size cap. Downloaded only when the
   * student allowed course files in Runway's settings (`sync.ts`); their links never leave the extension.
   */
  courseFiles: PendingFile[]
}

export const MAX_SYLLABUS_FILE_BYTES = 10 * 1024 * 1024
export const MAX_SYLLABUS_FILES_PER_COURSE = 2
const SYLLABUS_NAME = /syllab/i
// Not the syllabus even beside it (the user's own rule): a form, a sheet, a rubric, a make-up.
const NOT_THE_SYLLABUS = /(formula|cheat|rubric|make-?up|template|worksheet|\bform\b|reading list)/i
const FILE_KINDS = [
  { rank: 0, ext: /\.pdf$/i, type: /pdf/i },
  { rank: 1, ext: /\.docx$/i, type: /wordprocessingml/i },
  { rank: 2, ext: /\.(txt|html?)$/i, type: /^text\/(plain|html)/i },
]
/** 0 for a PDF, 1 for a Word file, 2 for text or HTML, null for anything Runway does not read. */
export function syllabusFileRank(name: string, contentType: string | null): number | null {
  for (const kind of FILE_KINDS) if (kind.ext.test(name) || (contentType !== null && kind.type.test(contentType))) return kind.rank
  return null
}

export async function crawl(client: CanvasClient, options: CrawlOptions = {}): Promise<CrawlResult> {
  const syllabusFiles: PendingFile[] = []
  const courseFiles: PendingFile[] = []
  const now = options.now ?? new Date()
  const maxDocs = options.maxDocumentsPerCourse ?? MAX_DOCUMENTS_PER_COURSE
  const maxFiles = options.maxFilesPerCourse ?? MAX_FILES_PER_COURSE
  const host = client.host
  const errors: SourceError[] = []
  let rateLimited = false

  const payload: SyncPayload = {
    canvasHost: host,
    capturedAt: now.toISOString(),
    courses: [],
    assignmentGroups: [],
    assignments: [],
    submissions: [],
    announcements: [],
    files: [],
    calendarEvents: [],
    sourceErrors: errors,
  }

  /** Run one read; record a failure and return the fallback. Signed-out always stops the sync. */
  async function safe<T>(courseId: number | null, source: string, read: () => Promise<T>, fallback: T): Promise<T> {
    if (rateLimited) {
      errors.push({ courseId, source, status: null, reason: 'rate_limited' })
      return fallback
    }
    try {
      return await read()
    } catch (error) {
      if (error instanceof SignedOut) throw error
      if (error instanceof RateLimited) rateLimited = true
      const status = error instanceof CanvasError ? error.status : null
      const reason = error instanceof CanvasError ? error.reason : 'error'
      errors.push({ courseId, source, status, reason })
      return fallback
    }
  }

  // ----- courses ----------------------------------------------------------------------------
  const rawCourses = (await client.getAll('/api/v1/courses', {
    enrollment_state: 'active',
    'include[]': ['term', 'teachers', 'total_scores'],
  })).map(obj)

  const kept: Raw[] = []
  for (const course of rawCourses) {
    const reason = skipReason(course, now)
    if (reason !== null) {
      errors.push({ courseId: null, source: 'courses', status: null, reason: `course_skipped:${reason}` })
    } else if (kept.length >= MAX_COURSES) {
      errors.push({ courseId: null, source: 'courses', status: null, reason: 'course_skipped:too_many' })
    } else {
      kept.push(course)
    }
  }

  for (const raw of kept) {
    const courseId = id(raw.id) as number
    const base = `/api/v1/courses/${courseId}`

    // Assignments first: their dates are a fallback for the term window.
    const rawAssignments = (await safe(courseId, 'assignments', () =>
      client.getAll(`${base}/assignments`, { 'include[]': ['all_dates', 'score_statistics'] }), [] as unknown[])).map(obj)
    const assignments = rawAssignments
      .map((a) => toAssignment(courseId, a))
      .filter((a): a is Assignment => a !== null)
    const means = new Map<number, number | null>()
    for (const a of rawAssignments) {
      const assignmentId = id(a.id)
      if (assignmentId !== null) means.set(assignmentId, classMean(a))
    }

    const groups = (await safe(courseId, 'assignment_groups', () => client.getAll(`${base}/assignment_groups`), [] as unknown[]))
      .map((g) => toGroup(courseId, obj(g)))
      .filter((g): g is AssignmentGroup => g !== null)

    const submissions = (await safe(courseId, 'submissions', () =>
      client.getAll(`${base}/students/submissions`, {
        'student_ids[]': ['self'],
        'include[]': ['submission_comments'],
      }), [] as unknown[]))
      .map((s) => toSubmission(obj(s), means))
      .filter((s): s is Submission => s !== null)

    const enrollments = await safe(courseId, 'enrollments', () =>
      client.getAll(`${base}/enrollments`, { user_id: 'self' }), [] as unknown[])
    const grade = enrollmentGrade(enrollments, raw)

    const users = await safe(courseId, 'staff', () =>
      client.getAll(`${base}/users`, {
        'include[]': ['enrollments'],
        'enrollment_type[]': ['teacher', 'ta'],
      }), [] as unknown[])

    const tabs = visibleTabs(await safe(courseId, 'tabs', () => client.getAll(`${base}/tabs`), [] as unknown[]))

    const single = obj(await safe(courseId, 'syllabus', () =>
      client.get(base, { 'include[]': ['syllabus_body'] }), {} as unknown))
    const syllabusBody = text(single.syllabus_body)
    // The verifier needs every course's zone (contract 3.2): the list's, else the single course
    // read's, else the browser's own.
    const timeZone = text(raw.time_zone) ?? text(single.time_zone) ?? options.defaultTimeZone ?? null

    const dates = assignments.flatMap((a) => (a.dueAt ? [a.dueAt] : []))
    const window = termWindow(raw, dates, now)
    const windowEnd = new Date(Date.parse(window.end) + ANNOUNCEMENT_GRACE_DAYS * 86_400_000).toISOString()

    const announcements: Announcement[] = []
    for (const a of await safe(courseId, 'announcements', () =>
      client.getAll('/api/v1/announcements', {
        'context_codes[]': [`course_${courseId}`],
        start_date: window.start,
        end_date: windowEnd,
      }), [] as unknown[])) {
      const { announcement, reason } = toAnnouncement(courseId, obj(a), host)
      if (announcement) announcements.push(announcement)
      else errors.push({ courseId, source: 'announcements', status: null, reason })
    }

    const events = (await safe(courseId, 'calendar_events', () =>
      client.getAll('/api/v1/calendar_events', {
        'context_codes[]': [`course_${courseId}`],
        type: 'event',
        start_date: window.start,
        end_date: window.end,
      }), [] as unknown[]))
      .map((e) => toCalendarEvent(courseId, obj(e)))
      .filter((e): e is CalendarEvent => e !== null)

    const externalLinks: ExternalLink[] = []
    const course: Course = toCourse({ ...raw, time_zone: timeZone }, {
      window,
      score: grade.score,
      grade: grade.grade,
      syllabusBody,
      tabs,
      staff: staffFrom(raw, users),
      externalLinks,
    })

    const { documents, files, pending } = await readDocuments(courseId, syllabusBody, externalLinks)
    syllabusFiles.push(...pending)
    course.documents = documents
    course.externalLinks = dedupeLinks(externalLinks)

    payload.courses.push(course)
    payload.assignmentGroups.push(...groups)
    payload.assignments.push(...assignments)
    payload.submissions.push(...submissions)
    payload.announcements.push(...announcements)
    payload.calendarEvents.push(...events)
    payload.files.push(...files)
  }

  // ----- where a syllabus may be ---------------------------------------------------------------
  interface Found { kind: 'page' | 'file'; key: string; title: string | null; source: string; depth: number; follow: boolean }

  /** A lookup that may find nothing: a 404 ("this course has no front page") is not an error. */
  async function discover<T>(courseId: number, source: string, read: () => Promise<T>, fallback: T): Promise<T> {
    return safe(courseId, source, async () => {
      try {
        return await read()
      } catch (error) {
        if (error instanceof CanvasError && error.status === 404) return fallback
        throw error
      }
    }, fallback)
  }

  async function findSyllabusLocations(courseId: number): Promise<Found[]> {
    const base = `/api/v1/courses/${courseId}`
    const out: Found[] = []
    const front = obj(await discover(courseId, 'front_page', () => client.get(`${base}/front_page`), null as unknown))
    const frontSlug = str(front.url)
    if (frontSlug) out.push({ kind: 'page', key: frontSlug, title: text(front.title), source: 'front_page', depth: 0, follow: true })
    for (const term of DISCOVERY_TERMS) {
      const pages = await discover(courseId, 'pages_search', () => client.get(`${base}/pages`, { search_term: term, per_page: '10' }), [] as unknown)
      for (const page of (Array.isArray(pages) ? pages : []).map(obj)) {
        const slug = str(page.url)
        const title = text(page.title)
        if (slug) out.push({ kind: 'page', key: slug, title, source: 'pages_search', depth: 0, follow: hasAny(title ?? '', SYLLABUS_WORDS) })
      }
      const files = await discover(courseId, 'files_search', () => client.get(`${base}/files`, { search_term: term, per_page: '10' }), [] as unknown)
      for (const file of (Array.isArray(files) ? files : []).map(obj)) {
        const fileId = id(file.id)
        if (fileId !== null) out.push({ kind: 'file', key: String(fileId), title: text(file.display_name), source: 'files_search', depth: 0, follow: false })
      }
    }
    return out
  }

  // ----- documents: syllabus links, then modules ---------------------------------------------
  async function readDocuments(
    courseId: number,
    syllabusBody: string | null,
    externalLinks: ExternalLink[],
  ): Promise<{ documents: CourseDocument[]; files: CourseFile[]; pending: PendingFile[] }> {
    const base = `/api/v1/courses/${courseId}`
    const documents: CourseDocument[] = []
    const files: CourseFile[] = []
    const found: PendingFile[] = []
    // The Syllabus tab links to exactly one file: that is the syllabus, whatever it is called.
    const soleLinkedFile = syllabusBody === null ? false : canvasTargets(syllabusBody, host).filter((t) => t.kind === 'file').length === 1
    const visited = new Set<string>()
    interface Target { kind: 'page' | 'file'; key: string; title: string | null; source: string; depth: number; follow: boolean }
    const queue: Target[] = []

    if (syllabusBody) {
      for (const link of externalHrefs(syllabusBody, host)) externalLinks.push({ title: link.label, url: link.url, kind: link.kind })
      for (const t of canvasTargets(syllabusBody, host)) {
        queue.push({ kind: t.kind, key: t.key, title: t.label, source: 'syllabus_link', depth: 1, follow: true })
      }
    }

    // Where else a syllabus lives, looked at before the modules: the course's front page, a page
    // and a file named for it. All are plain GETs of the student's own course.
    for (const found of await findSyllabusLocations(courseId)) queue.push(found)

    const modules = await safe(courseId, 'modules', async () => {
      const raw = (await client.getAll(`${base}/modules`, { 'include[]': ['items', 'content_details'] })).map(obj)
      for (const module of raw) {
        if (itemsCountShort(module)) {
          module.items = await client.getAll(str(module.items_url) as string, { 'include[]': ['content_details'] })
        }
      }
      return raw
    }, [] as Raw[])

    const items = moduleItems(modules)
    for (const item of items) {
      if ((item.type === 'ExternalUrl' || item.type === 'ExternalTool') && item.externalUrl) {
        try {
          externalLinks.push({ title: item.title || null, url: item.externalUrl, kind: item.type === 'ExternalTool' ? 'external_tool' : linkKind(new URL(item.externalUrl)) })
        } catch {
          // not a URL: skip
        }
      }
    }
    for (const item of readingOrder(items)) {
      if (item.type === 'Page' && item.pageUrl) {
        queue.push({ kind: 'page', key: item.pageUrl, title: item.title, source: 'module_page', depth: 0, follow: item.syllabusCandidate })
      } else if (item.type === 'File' && item.contentId !== null) {
        queue.push({ kind: 'file', key: String(item.contentId), title: item.title, source: 'module_file', depth: 0, follow: false })
      }
    }

    while (queue.length > 0) {
      const target = queue.shift() as Target
      const key = `${target.kind}:${target.key}`
      if (visited.has(key)) continue
      visited.add(key)

      if (target.kind === 'file') {
        if (files.length >= maxFiles) continue
        const file = await readFile(courseId, target.key, target.title, target.source === 'syllabus_link' && soleLinkedFile, found)
        if (file) files.push(file)
        continue
      }

      if (documents.length >= maxDocs) continue
      const page = obj(await safe(courseId, 'pages', () =>
        client.get(`${base}/pages/${encodeURIComponent(target.key)}`), null as unknown))
      const title = text(page.title) ?? target.title
      const purpose = purposeOf(title ?? '')
      const docId = `page:${id(page.page_id) ?? target.key}`
      const body = str(page.body)
      if (body === null) {
        if (Object.keys(page).length === 0) {
          documents.push({ id: docId, purpose, title, source: target.source, status: 'blocked' })
        } else {
          documents.push({ id: docId, purpose, title, source: target.source, status: 'empty' })
        }
        continue
      }
      const plain = htmlToText(body)
      if (plain === '') documents.push({ id: docId, purpose, title, source: target.source, status: 'empty' })
      else if (plain.length > MAX_DOCUMENT_TEXT) documents.push({ id: docId, purpose, title, source: target.source, status: 'too_large' })
      else documents.push({ id: docId, purpose, title, source: target.source, text: plain, status: 'ok' })

      for (const link of externalHrefs(body, host)) externalLinks.push({ title: link.label, url: link.url, kind: link.kind })
      if (target.follow && target.depth < MAX_LINK_DEPTH) {
        for (const t of canvasTargets(body, host)) {
          queue.push({ kind: t.kind, key: t.key, title: t.label, source: 'page_link', depth: target.depth + 1, follow: true })
        }
      }
    }
    const pending = found
      .sort((a, b) => (syllabusFileRank(a.displayName, a.contentType) ?? 9) - (syllabusFileRank(b.displayName, b.contentType) ?? 9) || a.fileId - b.fileId)
      .slice(0, MAX_SYLLABUS_FILES_PER_COURSE)
    return { documents, files, pending }
  }

  async function readFile(
    courseId: number,
    fileKey: string,
    linkTitle: string | null,
    soleSyllabusLink: boolean,
    found: PendingFile[],
  ): Promise<CourseFile | null> {
    const fileId = id(fileKey)
    if (fileId === null) return null
    let blocked = false
    const meta = obj(await safe(courseId, 'files', async () => {
      try {
        return await client.get(`/api/v1/files/${fileId}`)
      } catch (error) {
        if (error instanceof CanvasError && (error.status === 403 || error.status === 404 || error.status === 401)) {
          blocked = true
        }
        throw error
      }
    }, null as unknown))
    const name = text(meta.display_name)
    if (name === null) {
      // Unreadable: keep the id so the product can say "Runway could not open this file".
      return blocked ? { courseId, id: fileId, displayName: `File ${fileId}`, url: null, contentType: null, size: null, status: 'blocked' } : null
    }
    const locked = meta.locked_for_user === true || meta.hidden === true || meta.locked === true
    // A syllabus file to download later: named for the syllabus (the file's name or the link that led
    // here), or the one file the Syllabus tab links to; a PDF, Word or text file within the size cap;
    // and not a form, sheet or rubric. Its download `url` carries a token, so it stays in memory.
    const downloadUrl = str(meta.url)
    const contentType = text(meta['content-type']) ?? text(meta.content_type)
    const size = nonNegative(meta.size)
    const named = SYLLABUS_NAME.test(name) || SYLLABUS_NAME.test(linkTitle ?? '')
    const readable = !locked && downloadUrl !== null && syllabusFileRank(name, contentType) !== null &&
      (size === null || (size > 0 && size <= MAX_SYLLABUS_FILE_BYTES))
    if (readable) {
      const pending = { courseId, fileId, displayName: name, contentType, size, updatedAt: text(meta.updated_at) ?? text(meta.modified_at), downloadUrl }
      if ((named || soleSyllabusLink) && !NOT_THE_SYLLABUS.test(name)) found.push(pending)
      else courseFiles.push(pending) // only downloaded if the student allows course files
    }
    return {
      courseId,
      id: fileId,
      displayName: name,
      // The file's page on Canvas, not its download `url` (that one carries a verifier token).
      url: `https://${host}/courses/${courseId}/files/${fileId}`,
      contentType,
      size,
      status: locked ? 'blocked' : null,
    }
  }

  const clean = enforceLimits(payload)
  return {
    payload: clean,
    syllabusFiles,
    courseFiles,
    summary: {
      courses: clean.courses.length,
      skipped: rawCourses.length - clean.courses.length,
      assignments: clean.assignments.length,
      announcements: clean.announcements.length,
      documents: clean.courses.reduce((n, c) => n + c.documents.filter((d) => d.status === 'ok').length, 0),
      sourceErrors: clean.sourceErrors.length,
      requests: client.requests,
      rateLimited,
    },
  }
}

function dedupeLinks(links: ExternalLink[]): ExternalLink[] {
  const seen = new Set<string>()
  return links.filter((link) => {
    if (seen.has(link.url)) return false
    seen.add(link.url)
    return true
  })
}

