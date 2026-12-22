// The last step before sending: make the payload one the backend accepts.
// The backend rejects, never truncates (spec section 4), so one oversize announcement would lose
// the whole sync. Here an item over a limit is dropped (or an optional field set to null) and a
// `sourceErrors` entry says so; references are made consistent (a group, assignment or course that
// failed to load is not pointed at); duplicate ids keep their first copy.

import type { SourceError, SyncPayload } from '../payload.ts'
import { MAX_BODY, MAX_NAME, MAX_URL } from '../payload.ts'

const fits = (value: string | null | undefined, max: number) => value === null || value === undefined || value.length <= max
const nameOrNull = (value: string | null) => (fits(value, MAX_NAME) ? value : null)
const urlOrNull = (value: string | null) => (fits(value, MAX_URL) ? value : null)

function firstById<T>(items: T[], key: (item: T) => number): T[] {
  const seen = new Set<number>()
  return items.filter((item) => {
    const k = key(item)
    if (seen.has(k)) return false
    seen.add(k)
    return true
  })
}

export function enforceLimits(payload: SyncPayload): SyncPayload {
  const errors: SourceError[] = [...payload.sourceErrors]
  const tooLarge = (courseId: number | null, source: string) => {
    errors.push({ courseId, source, status: null, reason: 'too_large' })
  }
  /** `ok`, recording a too_large entry when it is false. */
  const kept = (ok: boolean, courseId: number | null, source: string) => {
    if (!ok) tooLarge(courseId, source)
    return ok
  }

  const courses = firstById(
    payload.courses.filter((c) => kept(fits(c.name, MAX_NAME), null, 'courses')),
    (c) => c.id,
  ).map((c) => {
    if (!fits(c.syllabusBody, MAX_BODY)) tooLarge(c.id, 'syllabus')
    return {
      ...c,
      code: nameOrNull(c.code),
      term: nameOrNull(c.term),
      timeZone: nameOrNull(c.timeZone),
      canvasCurrentGrade: nameOrNull(c.canvasCurrentGrade),
      instructorName: nameOrNull(c.instructorName),
      syllabusBody: fits(c.syllabusBody, MAX_BODY) ? c.syllabusBody : null,
      visibleTabs: c.visibleTabs.filter((t) => fits(t.label, MAX_NAME)),
      staff: c.staff
        .filter((s) => fits(s.id, MAX_NAME))
        .map((s) => ({ ...s, name: nameOrNull(s.name), roleLabel: nameOrNull(s.roleLabel) })),
      externalLinks: c.externalLinks
        .filter((l) => fits(l.url, MAX_URL))
        .map((l) => ({ ...l, title: nameOrNull(l.title), kind: nameOrNull(l.kind) })),
      documents: c.documents
        .filter((d) => fits(d.id, MAX_NAME))
        .map((d) => ({ ...d, title: nameOrNull(d.title), purpose: nameOrNull(d.purpose), source: nameOrNull(d.source) })),
    }
  })
  const courseIds = new Set(courses.map((c) => c.id))
  const inCourses = <T extends { courseId: number }>(items: T[]) => items.filter((i) => courseIds.has(i.courseId))

  const groups = firstById(inCourses(payload.assignmentGroups), (g) => g.id).filter((g) =>
    kept(fits(g.name, MAX_NAME), g.courseId, 'assignment_groups'),
  )
  const groupCourse = new Map(groups.map((g) => [g.id, g.courseId]))

  const assignments = firstById(inCourses(payload.assignments), (a) => a.id)
    .filter((a) => kept(fits(a.name, MAX_NAME), a.courseId, 'assignments'))
    .map((a) => ({
      ...a,
      // A group that failed to load (or belongs to another course) is not pointed at.
      groupId: a.groupId !== null && groupCourse.get(a.groupId) === a.courseId ? a.groupId : null,
      htmlUrl: urlOrNull(a.htmlUrl),
      submissionTypes: a.submissionTypes.filter((t) => fits(t, MAX_NAME)),
      otherDates: a.otherDates.map((d) => ({ ...d, title: nameOrNull(d.title) })),
    }))
  const assignmentIds = new Set(assignments.map((a) => a.id))

  const submissions = firstById(
    payload.submissions.filter((s) => assignmentIds.has(s.assignmentId)),
    (s) => s.assignmentId,
  ).map((s) => ({
    ...s,
    comments: s.comments
      .filter((c) => fits(c.text, MAX_BODY))
      .map((c) => ({ ...c, author: nameOrNull(c.author) })),
  }))

  const announcements = firstById(inCourses(payload.announcements), (a) => a.id)
    .filter((a) => kept(fits(a.title, MAX_NAME) && fits(a.body, MAX_BODY), a.courseId, 'announcements'))
    .map((a) => ({
      ...a,
      authorId: nameOrNull(a.authorId),
      authorName: nameOrNull(a.authorName),
      attachments: a.attachments
        .filter((f) => fits(f.id, MAX_NAME) && fits(f.displayName, MAX_NAME))
        .map((f) => ({ ...f, contentType: nameOrNull(f.contentType) })),
      links: a.links.filter((l) => fits(l.url, MAX_URL)).map((l) => ({ ...l, kind: nameOrNull(l.kind) })),
    }))

  const files = firstById(inCourses(payload.files), (f) => f.id)
    .filter((f) => fits(f.displayName, MAX_NAME))
    .map((f) => ({ ...f, url: urlOrNull(f.url), contentType: nameOrNull(f.contentType) }))

  const calendarEvents = firstById(inCourses(payload.calendarEvents), (e) => e.id)
    .filter((e) => kept(fits(e.title, MAX_NAME), e.courseId, 'calendar_events'))
    .map((e) => ({ ...e, locationName: nameOrNull(e.locationName) }))

  const sourceErrors = errors
    .map((e) => ({ ...e, courseId: e.courseId !== null && courseIds.has(e.courseId) ? e.courseId : null }))
    .slice(0, 1_000)

  return {
    ...payload,
    courses,
    assignmentGroups: groups,
    assignments,
    submissions,
    announcements,
    files,
    calendarEvents,
    sourceErrors,
  }
}
