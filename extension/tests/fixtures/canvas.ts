// Synthetic "recorded" Canvas responses, shaped like the real API as seen in
// docs/research/canvas-survey.md and probe 2 (field names, nulls, stubs, paging, hidden tabs).
// No real course, person or id: names are made up and the host is canvas.example.edu.

import type { Route } from '../fakeCanvas.ts'

export const STAT = 4411
export const ENGL = 4412
const H = 'https://canvas.example.edu'

const statCourse = {
  id: STAT,
  name: 'STAT 301: Intro to Statistical Methods',
  course_code: 'FA26 STAT 301 001',
  workflow_state: 'available',
  time_zone: 'America/Chicago',
  apply_assignment_group_weights: true,
  start_at: null,
  end_at: null,
  term: { id: 77, name: 'Fall 2026-2027', start_at: '2026-09-02T05:00:00Z', end_at: '2026-12-19T05:59:00Z' },
  teachers: [{ id: 1001, display_name: 'Dana Lee', avatar_image_url: 'https://canvas.example.edu/images/x.png' }],
  enrollments: [{ type: 'student', role: 'StudentEnrollment', computed_current_score: 84.1, computed_current_grade: null }],
}

const englCourse = {
  id: ENGL,
  name: 'ENGL 201: Writing About Places',
  course_code: 'FA26 ENGL 201 002',
  workflow_state: 'available',
  time_zone: 'America/Chicago',
  apply_assignment_group_weights: false,
  start_at: '2026-09-02T05:00:00Z',
  end_at: '2026-12-20T05:59:00Z',
  term: { id: 77, name: 'Fall 2026-2027', start_at: null, end_at: null },
  teachers: [{ id: 2001, display_name: 'Sam Ortiz' }],
  enrollments: [{ type: 'student', computed_current_score: 91.25, computed_current_grade: 'A-' }],
}

const training = {
  id: 9001,
  name: 'Library Training',
  course_code: 'LIB-TRAIN',
  workflow_state: 'available',
  term: { id: 1, name: 'Default Term', start_at: null, end_at: null },
  enrollments: [{ type: 'student' }],
}

const stub = { id: 9002, access_restricted_by_date: true }

// Announcements for ENGL come in two pages, linked by a `Link` header.
const englAnnouncements = Array.from({ length: 3 }, (_, i) => ({
  id: 7100 + i,
  title: `Reading for week ${i + 10}`,
  message: `<p>Read chapter ${i + 4} before class.</p>`,
  posted_at: `2026-11-${String(10 + i).padStart(2, '0')}T15:00:00Z`,
  delayed_post_at: null,
  created_at: `2026-11-${String(10 + i).padStart(2, '0')}T14:58:00Z`,
  context_code: `course_${ENGL}`,
  author: { id: 2001, display_name: 'Sam Ortiz' },
  user_name: 'Sam Ortiz',
  is_section_specific: false,
  attachments: [],
}))

export function canvasRoutes(): Record<string, Route> {
  return {
    '/api/v1/courses': { body: [statCourse, englCourse, training, stub] },

    // ----- STAT 301: everything readable ------------------------------------------------------
    [`/api/v1/courses/${STAT}`]: (url) =>
      url.searchParams.getAll('include[]').includes('syllabus_body')
        ? {
            body: {
              ...statCourse,
              syllabus_body:
                `<p>The full syllabus is <a href="${H}/courses/${STAT}/pages/syllabus" data-api-endpoint="${H}/api/v1/courses/${STAT}/pages/syllabus">here</a>. ` +
                `Office hours are in the <a href="https://docs.google.com/document/d/abc/edit">office hours doc</a>.</p>`,
            },
          }
        : { body: statCourse },
    [`/api/v1/courses/${STAT}/assignments`]: {
      body: [
        {
          id: 501,
          name: 'Midterm 2',
          due_at: '2026-12-10T20:00:00Z',
          all_dates: [
            { base: true, due_at: '2026-12-10T20:00:00Z', unlock_at: null, lock_at: null },
            { id: 9, title: 'Section 002', due_at: '2026-12-11T20:00:00Z', unlock_at: null, lock_at: null },
          ],
          unlock_at: null,
          lock_at: null,
          points_possible: 100,
          assignment_group_id: 31,
          omit_from_final_grade: false,
          submission_types: ['on_paper'],
          is_quiz_assignment: false,
          html_url: `${H}/courses/${STAT}/assignments/501`,
          score_statistics: { min: 40, max: 98, mean: 78.4 },
        },
        {
          id: 502,
          name: 'Quiz 9',
          due_at: '2026-12-04T05:59:00Z',
          all_dates: [{ base: true, due_at: '2026-12-04T05:59:00Z' }],
          points_possible: 10,
          assignment_group_id: 32,
          submission_types: ['online_quiz'],
          is_quiz_assignment: true,
          html_url: `${H}/courses/${STAT}/assignments/502`,
        },
        {
          id: 503,
          name: 'Reading reflection (no date)',
          due_at: null,
          points_possible: 5,
          assignment_group_id: 99, // a group that does not exist
          submission_types: ['online_text_entry'],
        },
      ],
    },
    [`/api/v1/courses/${STAT}/assignment_groups`]: {
      body: [
        { id: 31, name: 'Exams', group_weight: 60, rules: {} },
        { id: 32, name: 'Quizzes', group_weight: 40, rules: { drop_lowest: 1, never_drop: [502] } },
      ],
    },
    [`/api/v1/courses/${STAT}/students/submissions`]: {
      body: [
        {
          assignment_id: 502,
          score: 8.5,
          submitted_at: '2026-12-03T22:10:00Z',
          graded_at: '2026-12-04T16:00:00Z',
          submission_comments: [{ author_name: 'Dana Lee', comment: 'Nice work on question 3.' }],
        },
        { assignment_id: 501, score: null, submitted_at: null, graded_at: null, submission_comments: [] },
      ],
    },
    [`/api/v1/courses/${STAT}/enrollments`]: {
      body: [{ type: 'StudentEnrollment', grades: { current_score: 84.6, current_grade: null } }],
    },
    [`/api/v1/courses/${STAT}/users`]: {
      body: [
        { id: 1001, name: 'Dana Lee', enrollments: [{ type: 'TeacherEnrollment', role: 'Principal Instructor' }] },
        { id: 1002, name: 'Avery Kim', enrollments: [{ type: 'TaEnrollment', role: 'TaEnrollment' }] },
        { id: 1003, name: 'Jordan Park', enrollments: [{ type: 'TaEnrollment', role: 'Grader' }] },
      ],
    },
    [`/api/v1/courses/${STAT}/tabs`]: {
      body: [
        { id: 'home', label: 'Home', type: 'internal' },
        { id: 'modules', label: 'Modules', type: 'internal' },
        { id: 'context_external_tool_5', label: 'Gradescope', type: 'external' },
        { id: 'files', label: 'Files', type: 'internal', hidden: true },
      ],
    },
    '/api/v1/announcements': (url) => {
      const codes = url.searchParams.getAll('context_codes[]')
      if (codes.length > 1) {
        // Several courses in one request (the announcement check): every course's posts, each
        // carrying its context_code.
        const one = canvasRoutes()['/api/v1/announcements'] as (u: URL) => { body?: unknown }
        const all = codes.flatMap((code) => {
          const single = new URL(url)
          single.searchParams.delete('context_codes[]')
          single.searchParams.append('context_codes[]', code)
          const first = one(single).body as unknown[]
          if (code !== `course_${ENGL}`) return first
          single.searchParams.set('page', '2')
          return [...first, ...(one(single).body as unknown[])]
        })
        return { body: all }
      }
      const course = codes[0]
      if (course === `course_${STAT}`) {
        return {
          body: [
            {
              id: 301,
              context_code: `course_${STAT}`,
              title: 'Midterm 2 moved',
              message: '<p>Midterm 2 is now on <strong>Thu Dec 10</strong>. <img src="/x.png"> See <a href="https://example.org/stat-site">the course site</a>.</p>',
              posted_at: '2026-11-30T15:02:00Z',
              delayed_post_at: null,
              created_at: '2026-11-30T15:01:00Z',
              author: { id: 1001, display_name: 'Dana Lee' },
              user_name: 'Dana Lee',
              is_section_specific: false,
              attachments: [{ id: 55, display_name: 'Exam info.pdf', 'content-type': 'application/pdf', url: `${H}/files/55/download?verifier=v0` }],
            },
            {
              id: 302,
              context_code: `course_${STAT}`,
              title: 'Delayed post with no author',
              message: '<p>Quiz 9 opens tonight.</p>',
              posted_at: null,
              delayed_post_at: '2026-12-01T14:00:00Z',
              created_at: '2026-11-28T10:00:00Z',
              author: {},
              user_name: null,
              is_section_specific: true,
              attachments: [],
            },
            { id: 303, context_code: `course_${STAT}`, title: 'No time at all', message: '<p>?</p>', posted_at: null, delayed_post_at: null, created_at: null, author: {} },
          ],
        }
      }
      // ENGL: two pages; the first has a Link header with rel="next".
      if (url.searchParams.get('page') === '2') return { body: englAnnouncements.slice(2) }
      const next = new URL(url)
      next.searchParams.set('page', '2')
      return {
        body: englAnnouncements.slice(0, 2),
        headers: { Link: `<${next.toString()}>; rel="next", <${url.toString()}>; rel="current"` },
      }
    },
    '/api/v1/calendar_events': (url) =>
      url.searchParams.get('context_codes[]') === `course_${STAT}`
        ? {
            body: [
              { id: 801, title: 'Review session', start_at: '2026-12-08T23:00:00Z', end_at: '2026-12-09T00:30:00Z', all_day: false, location_name: 'Room 1101' },
              { id: 802, title: 'Quiz 9 due', start_at: '2026-12-04T06:00:00Z', end_at: '2026-12-04T06:00:00Z', all_day: true, location_name: null },
            ],
          }
        : { body: [] },
    [`/api/v1/courses/${STAT}/modules`]: {
      body: [
        {
          id: 1,
          name: 'Start here',
          position: 1,
          items_count: 4,
          items_url: `${H}/api/v1/courses/${STAT}/modules/1/items`,
          items: [
            { id: 11, title: 'Course info', type: 'SubHeader', indent: 0 },
            { id: 12, title: 'Week-by-week plan', type: 'Page', indent: 1, page_url: 'week-by-week-plan' },
            { id: 13, title: 'Welcome video', type: 'ExternalUrl', indent: 0, external_url: 'https://www.youtube.com/watch?v=abc' },
            { id: 14, title: 'Gradescope', type: 'ExternalTool', indent: 0, external_url: 'https://www.gradescope.com/courses/1' },
          ],
        },
        {
          id: 2,
          name: 'Week 14',
          position: 2,
          items_count: 3,
          items_url: `${H}/api/v1/courses/${STAT}/modules/2/items`,
          items: [
            { id: 21, title: 'Lecture notes 14', type: 'Page', indent: 0, page_url: 'lecture-notes-14' },
            { id: 22, title: 'Exam 2 review sheet', type: 'File', indent: 0, content_id: 56 },
          ],
        },
      ],
    },
    // Module 2 reports 3 items but sent 2: the rest come from items_url.
    [`/api/v1/courses/${STAT}/modules/2/items`]: {
      body: [
        { id: 21, title: 'Lecture notes 14', type: 'Page', indent: 0, page_url: 'lecture-notes-14' },
        { id: 22, title: 'Exam 2 review sheet', type: 'File', indent: 0, content_id: 56 },
        { id: 23, title: 'Hidden handout', type: 'File', indent: 0, content_id: 57 },
      ],
    },
    [`/api/v1/courses/${STAT}/pages/syllabus`]: {
      body: {
        page_id: 900,
        url: 'syllabus',
        title: 'Syllabus',
        body: `<h2>Grading</h2><p>Exams 60%, quizzes 40%.</p><p>Midterm 2: Dec 10.</p><p>See the <a href="${H}/courses/${STAT}/pages/week-by-week-plan">plan</a> and <a href="${H}/courses/${STAT}/files/58" data-api-endpoint="${H}/api/v1/courses/${STAT}/files/58">rubric</a>.</p>`,
      },
    },
    // The plan links back to the syllabus: a loop the visited set must stop.
    [`/api/v1/courses/${STAT}/pages/week-by-week-plan`]: {
      body: {
        page_id: 901,
        url: 'week-by-week-plan',
        title: 'Week-by-week plan',
        body: `<ul><li>Week 14: review</li><li>Week 15: Midterm 2</li></ul><p><a href="${H}/courses/${STAT}/pages/syllabus">Back to the syllabus</a></p>`,
      },
    },
    [`/api/v1/courses/${STAT}/pages/lecture-notes-14`]: {
      body: { page_id: 902, url: 'lecture-notes-14', title: 'Lecture notes 14', body: '<p>Confidence intervals &amp; tests.</p>' },
    },
    '/api/v1/files/56': {
      body: { id: 56, display_name: 'Exam 2 review.pdf', 'content-type': 'application/pdf', size: 120331, url: `${H}/files/56/download?download_frd=1&verifier=v0`, locked_for_user: false, hidden: false },
    },
    '/api/v1/files/57': { status: 403, body: { status: 'unauthorized', errors: [{ message: 'user not authorized to perform that action' }] } },
    '/api/v1/files/58': {
      body: { id: 58, display_name: 'Project rubric.docx', 'content-type': 'application/vnd.openxmlformats-officedocument.wordprocessingml.document', size: 20480, url: `${H}/files/58/download?verifier=v0`, locked_for_user: false },
    },

    // ----- ENGL 201: hidden tabs, no syllabus, points course -----------------------------------
    [`/api/v1/courses/${ENGL}`]: { body: { ...englCourse, syllabus_body: null } },
    [`/api/v1/courses/${ENGL}/assignments`]: {
      body: [
        { id: 601, name: 'Essay 3', due_at: '2026-12-12T05:59:00Z', points_possible: 100, assignment_group_id: 41, submission_types: ['online_upload'] },
      ],
    },
    // Assignment groups fail here (as a hidden-tab endpoint would); the sync still goes on.
    [`/api/v1/courses/${ENGL}/assignment_groups`]: { status: 404, body: { errors: [{ message: 'not found' }] } },
    [`/api/v1/courses/${ENGL}/students/submissions`]: { body: [] },
    [`/api/v1/courses/${ENGL}/enrollments`]: { body: [{ type: 'StudentEnrollment', grades: { current_score: 91.25, current_grade: 'A-' } }] },
    [`/api/v1/courses/${ENGL}/users`]: { status: 401, body: { status: 'unauthorized', errors: [{ message: 'user not authorized to perform that action' }] } },
    [`/api/v1/courses/${ENGL}/tabs`]: { body: [{ id: 'home', label: 'Home', type: 'internal' }] },
    [`/api/v1/courses/${ENGL}/modules`]: { body: [] },
  }
}
