import { describe, expect, it } from 'vitest'
import {
  canvasTargets,
  enrollmentGrade,
  externalHrefs,
  htmlToText,
  id,
  localDate,
  postedAt,
  skipReason,
  staffFrom,
  termWindow,
  time,
  toAnnouncement,
  toAssignment,
  toGroup,
  toSubmission,
} from '../src/canvas/parse.ts'

const HOST = 'canvas.example.edu'
const now = new Date('2026-12-05T18:00:00Z')

describe('announcement times (spec 4: postedAt fallbacks)', () => {
  it('uses posted_at first', () => {
    expect(postedAt({ posted_at: '2026-11-30T15:02:00Z', delayed_post_at: '2026-11-29T00:00:00Z', created_at: '2026-11-28T00:00:00Z' }))
      .toEqual({ at: '2026-11-30T15:02:00Z', source: 'posted_at' })
  })
  it('falls back to delayed_post_at', () => {
    expect(postedAt({ posted_at: null, delayed_post_at: '2026-12-01T14:00:00Z', created_at: '2026-11-28T10:00:00Z' }))
      .toEqual({ at: '2026-12-01T14:00:00Z', source: 'delayed_post_at' })
  })
  it('then to created_at', () => {
    expect(postedAt({ posted_at: null, created_at: '2026-11-28T10:00:00Z' })).toEqual({ at: '2026-11-28T10:00:00Z', source: 'created_at' })
  })
  it('drops an announcement with no time at all, with a reason', () => {
    expect(toAnnouncement(1, { id: 9, title: 't', message: 'm', author: {} }, HOST)).toEqual({ announcement: null, reason: 'no_posted_at' })
  })
})

describe('announcement authors (spec 4)', () => {
  const base = { id: 9, title: 'T', message: '<p>Hi</p>', posted_at: '2026-11-30T15:02:00Z' }
  it('author {} gives null id and name, even when user_name is set', () => {
    const { announcement } = toAnnouncement(1, { ...base, author: {}, user_name: 'Someone' }, HOST)
    expect(announcement?.authorId).toBeNull()
    expect(announcement?.authorName).toBeNull()
  })
  it('authorId is String(author.id)', () => {
    const { announcement } = toAnnouncement(1, { ...base, author: { id: 1001, display_name: 'Dana Lee' } }, HOST)
    expect(announcement?.authorId).toBe('1001')
    expect(announcement?.authorName).toBe('Dana Lee')
  })
  it('keeps the body verbatim and notes images and outside links', () => {
    const body = '<p>See <a href="https://docs.google.com/d/1">this</a> and <a href="/courses/1/pages/x">that</a></p><img src="a.png">'
    const { announcement } = toAnnouncement(1, { ...base, message: body, author: {} }, HOST)
    expect(announcement?.body).toBe(body)
    expect(announcement?.hasImages).toBe(true)
    expect(announcement?.links).toEqual([{ url: 'https://docs.google.com/d/1', kind: 'google_doc' }])
  })
})

describe('courses to keep (spec 3.1)', () => {
  const course = { id: 1, name: 'STAT 301', course_code: 'STAT 301', workflow_state: 'available', term: { name: 'Fall 2026-2027' }, enrollments: [{ type: 'student' }] }
  it('keeps an academic course the student takes', () => expect(skipReason(course)).toBeNull())
  it('skips stubs, non-academic terms, unpublished courses and teaching roles', () => {
    expect(skipReason({ id: 2, access_restricted_by_date: true })).toBe('restricted')
    expect(skipReason({ ...course, term: { name: 'Default Term' } })).toBe('not_academic_term')
    expect(skipReason({ ...course, term: { name: 'Ongoing' } })).toBe('not_academic_term')
    expect(skipReason({ ...course, workflow_state: 'unpublished' })).toBe('not_available')
    expect(skipReason({ ...course, enrollments: [{ type: 'ta' }] })).toBe('not_student')
    expect(skipReason({ ...course, course_code: '' })).toBe('no_code')
  })
  it('accepts "Spring 2027" and "2026 Fall" term names', () => {
    expect(skipReason({ ...course, term: { name: 'Spring 2027' } })).toBeNull()
    expect(skipReason({ ...course, term: { name: '2026 Fall (1272)' } })).toBeNull()
  })

  it('skips a past course whose enrollment Canvas still calls active (term ended over 14 days ago)', () => {
    const now = new Date('2026-12-05T18:00:00Z')
    const term = (end: string | null) => ({ name: 'Spring 2026', end_at: end })
    expect(skipReason({ ...course, term: term('2026-05-09T05:00:00Z') }, now)).toBe('term_ended')
    // No term end: the course's own end decides.
    expect(skipReason({ ...course, term: term(null), end_at: '2024-05-11T05:00:00Z' }, now)).toBe('term_ended')
    // Ended 10 days ago: still kept (late grades and final comments).
    expect(skipReason({ ...course, term: term('2026-11-25T06:00:00Z') }, now)).toBeNull()
    // Current, or no date at all: kept.
    expect(skipReason({ ...course, term: term('2026-12-19T05:59:00Z') }, now)).toBeNull()
    expect(skipReason({ ...course, term: term(null) }, now)).toBeNull()
    // Without a clock nothing is skipped for its dates.
    expect(skipReason({ ...course, term: term('2026-05-09T05:00:00Z') })).toBeNull()
  })
})

describe('term window fallbacks (spec 3.1)', () => {
  it('term, then course, then assignments, then the last 120 days', () => {
    expect(termWindow({ term: { start_at: '2026-09-02T05:00:00Z', end_at: '2026-12-19T05:59:00Z' } }, [], now).source).toBe('term')
    expect(termWindow({ term: {}, start_at: '2026-09-01T00:00:00Z', end_at: '2026-12-20T00:00:00Z' }, [], now).source).toBe('course')
    const byAssignments = termWindow({ term: {} }, ['2026-12-10T20:00:00Z', '2026-09-10T20:00:00Z'], now)
    expect(byAssignments).toEqual({ start: '2026-09-10T20:00:00Z', end: '2026-12-10T20:00:00Z', source: 'assignments' })
    const recent = termWindow({}, [], now)
    expect(recent.source).toBe('recent')
    expect(Date.parse(recent.end) - Date.parse(recent.start)).toBe(120 * 86_400_000)
  })
})

describe('dates in the course time zone (spec 5.1)', () => {
  it('converts with the course zone across the DST change, never a fixed offset', () => {
    // 04:30Z on Nov 1 is 11:30 pm Oct 31 in CDT (-05:00); on Nov 2 it is 10:30 pm Nov 1 in CST (-06:00).
    expect(localDate('2026-11-01T04:30:00Z', 'America/Chicago')).toBe('2026-10-31')
    expect(localDate('2026-11-02T04:30:00Z', 'America/Chicago')).toBe('2026-11-01')
    expect(localDate('2026-11-02T05:30:00Z', 'America/Chicago')).toBe('2026-11-01')
    expect(localDate('2026-11-02T06:30:00Z', 'America/Chicago')).toBe('2026-11-02')
  })
  it('an unknown zone falls back to UTC instead of failing', () => {
    expect(localDate('2026-11-02T04:30:00Z', 'Not/AZone')).toBe('2026-11-02')
  })
  it('accepts only times with an offset', () => {
    expect(time('2026-12-10T20:00:00Z')).toBe('2026-12-10T20:00:00Z')
    expect(time('2026-12-10T14:00:00-06:00')).toBe('2026-12-10T14:00:00-06:00')
    expect(time('2026-12-10T20:00:00')).toBeNull()
    expect(time('2026-12-10')).toBeNull()
    expect(time(1765396800)).toBeNull()
  })
})

describe('assignments and grades', () => {
  it('takes the base date from all_dates and keeps the rest as otherDates', () => {
    const a = toAssignment(1, {
      id: 5, name: 'Midterm', due_at: '2026-12-11T20:00:00Z', assignment_group_id: 3,
      all_dates: [
        { title: 'Section 2', due_at: '2026-12-11T20:00:00Z' },
        { base: true, due_at: '2026-12-10T20:00:00Z' },
      ],
    })
    expect(a?.dueAt).toBe('2026-12-10T20:00:00Z')
    expect(a?.otherDates).toEqual([{ title: 'Section 2', dueAt: '2026-12-11T20:00:00Z', unlockAt: null, lockAt: null }])
  })
  it('keeps an assignment with no due date', () => {
    expect(toAssignment(1, { id: 6, name: 'Reflection', due_at: null })?.dueAt).toBeNull()
  })
  it('drops what has no id or no name', () => {
    expect(toAssignment(1, { name: 'x' })).toBeNull()
    expect(toAssignment(1, { id: 7, name: '  ' })).toBeNull()
  })
  it('a zero score is a grade; a negative or text score is not', () => {
    const means = new Map<number, number | null>()
    expect(toSubmission({ assignment_id: 1, score: 0 }, means)?.score).toBe(0)
    expect(toSubmission({ assignment_id: 1, score: -2 }, means)?.score).toBeNull()
    expect(toSubmission({ assignment_id: 1, score: '9' }, means)?.score).toBeNull()
  })
  it('reads drop rules, and none when the rules object is empty', () => {
    expect(toGroup(1, { id: 3, name: 'Quizzes', group_weight: 20, rules: { drop_lowest: 1, never_drop: [9] } })?.rules)
      .toEqual({ dropLowest: 1, dropHighest: null, neverDrop: [9] })
    expect(toGroup(1, { id: 4, name: 'Exams', group_weight: null, rules: {} })).toEqual({ courseId: 1, id: 4, name: 'Exams', weight: 0, rules: null })
  })
  it('the enrollment grade comes from the enrollments call, then from the course list', () => {
    expect(enrollmentGrade([{ type: 'StudentEnrollment', grades: { current_score: 84.6, current_grade: null } }], {}))
      .toEqual({ score: 84.6, grade: null })
    expect(enrollmentGrade([], { enrollments: [{ type: 'student', computed_current_score: 80, computed_current_grade: 'B' }] }))
      .toEqual({ score: 80, grade: 'B' })
  })
  it('ids are positive safe integers only', () => {
    expect(id(5)).toBe(5)
    expect(id('5')).toBe(5)
    expect(id(0)).toBeNull()
    expect(id(true)).toBeNull()
    expect(id(1.5)).toBeNull()
    expect(id('5abc')).toBeNull()
  })
})

describe('staff (spec 3.5)', () => {
  it('merges course teachers with teacher and TA enrollments, keeping custom role names', () => {
    const staff = staffFrom(
      { teachers: [{ id: 1, display_name: 'Dana Lee' }] },
      [
        { id: 1, name: 'Dana Lee', enrollments: [{ type: 'TeacherEnrollment', role: 'Principal Instructor' }] },
        { id: 2, name: 'Avery Kim', enrollments: [{ type: 'TaEnrollment', role: 'Grader' }] },
        { id: 3, name: 'Not staff', enrollments: [{ type: 'StudentEnrollment' }] },
      ],
    )
    expect(staff).toEqual([
      { id: '1', name: 'Dana Lee', role: 'teacher', roleLabel: 'Principal Instructor' },
      { id: '2', name: 'Avery Kim', role: 'ta', roleLabel: 'Grader' },
    ])
  })
})

describe('HTML (no DOM in a service worker)', () => {
  it('turns HTML into plain text with entities decoded and scripts removed', () => {
    expect(htmlToText('<h2>Grading</h2><p>A &amp; B&nbsp;&lt;3</p><script>alert(1)</script><p>x&#39;s</p>'))
      .toBe("Grading\nA & B <3\nx's")
  })
  it('finds Canvas pages and files, including data-api-endpoint anchors', () => {
    const html =
      `<a href="https://${HOST}/courses/1/pages/week-1">Week 1</a>` +
      `<a class="instructure_file_link" href="https://${HOST}/courses/1/files/55?wrap=1" data-api-endpoint="https://${HOST}/api/v1/courses/1/files/55">Syllabus.pdf</a>` +
      `<a href="/courses/1/pages/a%20b">rel</a>` +
      `<a href="https://other.example.org/courses/1/pages/x">elsewhere</a>`
    expect(canvasTargets(html, HOST)).toEqual([
      { kind: 'page', key: 'week-1', label: 'Week 1' },
      { kind: 'file', key: '55', label: 'Syllabus.pdf' },
      { kind: 'page', key: 'a b', label: 'rel' },
    ])
    expect(externalHrefs(html, HOST).map((l) => l.url)).toEqual(['https://other.example.org/courses/1/pages/x'])
  })
  it('ignores javascript: and mailto: links', () => {
    expect(externalHrefs('<a href="javascript:alert(1)">x</a><a href="mailto:a@b.c">m</a>', HOST)).toEqual([])
  })
})

describe('htmlToText on a grade table', () => {
  it('keeps the cells of a row apart and the rows on their own lines', () => {
    const html = '<table><tr><td>A</td><td>93</td><td>100</td></tr><tr><td>AB</td><td>88</td><td>92.9</td></tr></table>'
    expect(htmlToText(html)).toBe('A 93 100\nAB 88 92.9')
  })
})
