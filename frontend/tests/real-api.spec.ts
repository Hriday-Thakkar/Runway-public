// S5: the screens against the real API shapes (VITE_DEMO unset, port 5176). Every `/api` call is
// answered here with `page.route`, so no backend is needed; the checks are what the app sends and shows.
import { expect, test, type Page, type Route } from '@playwright/test'

const today = new Date().toISOString().slice(0, 10)
const me = (sync: Record<string, unknown> = { state: 'syncing', lastSyncAt: null }) => ({
  user: { id: 'u_1', name: 'Test Student', initials: 'TS', role: 'student', timezone: 'UTC' },
  csrfToken: 'tok_s5',
  sync,
  needsYouCount: 1,
})
const changeCard = (state: string) => ({
  id: 'dc_15', kind: 'change', state, classKey: 'STAT', title: 'Midterm 2 moved', createdAt: `${today}T09:12:00+00:00`,
  explanation: { text: 'The instructor posted the new date, so Runway moved your study time.', state: 'ai', numbersChecked: true },
  changed: null, effects: [], certainty: null,
  quote: { text: 'Midterm 2 moves to Friday.', sourceId: 'src_1', sourceLabel: 'STAT 301 · Canvas announcement' },
  actions: state === 'undone' ? ['redo_plan', 'revert_date', 'see_source'] : ['undo_plan', 'revert_date', 'see_source'],
  date: { item: 'STAT 301 Midterm 2', from: '2026-12-09T11:00:00+00:00', to: '2026-12-11T11:00:00+00:00' },
})
const home = {
  today, term: { week: 14, weeks: 15 },
  greeting: { firstName: 'Test', dueThisWeek: 1, focusClassKey: null },
  nextBlock: null, needsYou: [changeCard('applied')],
  plannedThisWeek: { hours: 6.5, classCount: 1, onTimePct: 90, avgDaysEarly: 1 },
  classes: [{ key: 'STAT', code: 'STAT 301', short: 'Statistics', color: 'class-stat', letter: null, grade: null, goal: null, confidence: null, label: null, next: null }],
  comingUp: [], hoursByDay: [0, 1, 2, 3, 4, 5, 6].map((i) => ({ date: new Date(Date.now() + i * 86_400_000).toISOString().slice(0, 10), hours: i, isToday: i === 0 })),
  plannedAround: [], comingWeeks: [], whatChanged: changeCard('applied'), alsoToday: [],
}
const plan = { version: 'v15', updatedAt: `${today}T09:00:00+00:00`, weekStart: today, totalHours: 6.5, bandWord: 'Normal', quietNote: null, notEverythingFits: null, blocks: [], events: [], deadlines: [] }

type Handler = (route: Route) => Promise<void> | void
async function serve(page: Page, over: Record<string, Handler> = {}) {
  let card = changeCard('applied')
  const json = (route: Route, body: unknown, status = 200) => route.fulfill({ status, contentType: 'application/json', body: JSON.stringify(body) })
  await page.route('**/api/**', async (route) => {
    const url = new URL(route.request().url())
    const key = `${route.request().method()} ${url.pathname}`
    if (over[key]) return over[key](route)
    if (key === 'GET /api/auth/me') return json(route, me())
    if (key === 'GET /api/home') return json(route, home)
    if (key === 'GET /api/plan') return json(route, plan)
    if (key === 'GET /api/notifications') {
      const needs = url.searchParams.get('tab') === 'needs-you'
      const items = needs === (card.state === 'applied') ? [card] : []
      return json(route, { items, counts: { needsYou: card.state === 'applied' ? 1 : 0, updates: 0 } })
    }
    if (key === 'POST /api/decisions/dc_15/undo') { card = changeCard('undone'); return json(route, { card, planVersion: 'v16' }) }
    if (key === 'POST /api/decisions/dc_15/redo') { card = changeCard('applied'); return json(route, { card, planVersion: 'v17' }) }
    return json(route, { error: { code: 'not_found', message: 'Not here.' } }, 404)
  })
}

test('Home renders the real /api/home shape, and Undo sends POST /api/decisions/dc_15/undo with the CSRF header', async ({ page }) => {
  await serve(page)
  await page.goto('/')
  await expect(page.getByRole('heading', { level: 1, name: 'Good morning, Test' })).toBeVisible()
  await expect(page.getByText('No grade yet')).toBeVisible()
  await expect(page.getByRole('navigation', { name: 'Main' })).toContainText('Syncing…')
  await expect(page.getByText('Demo · resets on reload')).toHaveCount(0)
  const sent = page.waitForRequest((r) => r.method() === 'POST' && r.url().endsWith('/api/decisions/dc_15/undo'))
  await page.getByRole('button', { name: 'Undo plan, keep new date' }).click()
  const req = await sent
  expect(req.headers()['x-csrf-token']).toBe('tok_s5')
  expect(req.postData()).toBeNull()
  await expect(page.getByRole('button', { name: 'Redo plan' })).toBeVisible()
  await expect(page.getByRole('status').filter({ hasText: 'Plan undone.' })).toBeVisible()
})

test('a 401 from a signed-in call sends the visitor to sign in', async ({ page }) => {
  let signedIn = true
  await serve(page, {
    'GET /api/auth/me': (r) => r.fulfill({ status: signedIn ? 200 : 401, contentType: 'application/json', body: JSON.stringify(signedIn ? me() : { error: { code: 'not_signed_in', message: 'Sign in.' } }) }),
    'GET /api/home': (r) => {
      signedIn = false
      return r.fulfill({ status: 401, contentType: 'application/json', body: JSON.stringify({ error: { code: 'not_signed_in', message: 'Sign in.' } }) })
    },
  })
  await page.goto('/')
  await expect(page).toHaveURL(/\/login$/)
})

test('a failed load shows the inline line and Try again, never raw error text', async ({ page }) => {
  let fail = true
  await serve(page, {
    'GET /api/home': (r) => (fail
      ? r.fulfill({ status: 500, contentType: 'application/json', body: JSON.stringify({ error: { code: 'internal', message: 'Traceback (most recent call last)' } }) })
      : r.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify(home) })),
  })
  await page.goto('/')
  await expect(page.getByRole('alert')).toHaveText("Couldn't load your week. Try again.")
  await expect(page.getByText('Traceback')).toHaveCount(0)
  fail = false
  await page.getByRole('button', { name: 'Try again' }).click()
  await expect(page.getByRole('heading', { level: 1, name: 'Good morning, Test' })).toBeVisible()
})

test('nav sync line follows me.sync: expired Canvas session and missing extension are links to Connect', async ({ page }) => {
  await serve(page, { 'GET /api/auth/me': (r) => r.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify(me({ state: 'canvas_session_expired', lastSyncAt: null })) }) })
  await page.goto('/')
  await expect(page.getByRole('link', { name: 'Log into Canvas' })).toHaveAttribute('href', '/connect')
  await page.unroute('**/api/**')
  await serve(page, { 'GET /api/auth/me': (r) => r.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify(me({ state: 'extension_missing', lastSyncAt: null })) }) })
  await page.reload()
  await expect(page.getByRole('link', { name: 'Install the extension' })).toHaveAttribute('href', '/connect')
})

// A real class with no goal yet: the API sends goal and confidence as null (contract 3.3 "Nulls").
// Before this, the page read `confidence.label` and went blank.
const unratedClass = {
  class: { key: 'CS639', code: 'COMPSCI639', name: 'Undergraduate Elective Topics in Computing', instructor: 'Prof. Test' },
  grade: { canvas: 95.5, forConfidence: 95.5, letter: 'A' },
  goal: null,
  confidence: null,
  finalNeeded: {},
  why: [],
  standingNote: null,
  toStudy: [],
  comingUp: [{ title: 'Final Project', dueAt: `${today}T23:59:00+00:00`, sourceNote: 'From Canvas', kind: 'assignment' }],
}

test('a class with no goal or confidence renders, with no Why list and no confidence slider', async ({ page }) => {
  const errors: string[] = []
  page.on('pageerror', (e) => errors.push(e.message))
  let asked = ''
  await serve(page, {
    'GET /api/classes/CS639': (r) => { asked = new URL(r.request().url()).pathname; return r.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify(unratedClass) }) },
  })
  await page.goto('/classes/cs639')
  await expect(page.getByRole('heading', { level: 1, name: unratedClass.class.name })).toBeVisible()
  expect(asked).toBe('/api/classes/CS639') // the lowercase route asks for the uppercase key
  await expect(page.getByText('Not rated yet. Runway rates a class once it has read your grades from Canvas.')).toBeVisible()
  await expect(page.getByText('No goal set', { exact: true })).toBeVisible()
  await expect(page.getByText('95.5%')).toBeVisible()
  await expect(page.getByRole('heading', { name: 'Coming up' })).toBeVisible()
  await expect(page.getByRole('heading', { name: /Why Runway says/ })).toHaveCount(0)
  await expect(page.getByRole('heading', { name: /How sure do you feel/ })).toHaveCount(0)
  await expect(page.getByRole('img', { name: /Grade .* goal/ })).toHaveCount(0)
  expect(errors).toEqual([])
})

// G1: the goal control sends exactly { letter } (the server derives the percent), with the CSRF header,
// then the class is read again and shows the goal.
test('Set your goal sends PUT /api/classes/CS639/goal with only the letter, then shows the goal', async ({ page }) => {
  let goal: { letter: string; pct: number } | null = null
  let body: unknown = null
  let csrf: string | undefined
  const rated = { label: 'On track', value: 0.8, previous: null, reason: null, student: null, blend: 0.8 }
  await serve(page, {
    'GET /api/classes/CS639': (r) => r.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify({ ...unratedClass, goal, confidence: goal ? rated : null }) }),
    'PUT /api/classes/CS639/goal': (r) => {
      body = r.request().postDataJSON()
      csrf = r.request().headers()['x-csrf-token']
      goal = { letter: 'AB', pct: 88 }
      return r.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify({ goal, confidence: rated }) })
    },
  })
  await page.goto('/classes/cs639')
  await expect(page.getByRole('heading', { name: 'Set your goal for COMPSCI639' })).toBeVisible()
  await expect(page.getByRole('button', { name: 'Save goal' })).toBeDisabled()
  await page.getByRole('button', { name: 'AB', exact: true }).click()
  await page.getByRole('button', { name: 'Save goal' }).click()
  await expect(page.getByRole('status').filter({ hasText: 'Saved.' })).toHaveText('Saved. COMPSCI639 is now rated against your AB goal.')
  expect(body).toEqual({ letter: 'AB' })
  expect(csrf).toBe('tok_s5')
  await expect(page.getByText('Goal AB (88%).')).toBeVisible()
  await expect(page.getByRole('heading', { name: 'Your goal for COMPSCI639' })).toBeVisible()
  await expect(page.getByText('On track', { exact: true }).first()).toBeVisible()
})

test('a failed goal save says nothing changed and keeps the pick', async ({ page }) => {
  await serve(page, {
    'GET /api/classes/CS639': (r) => r.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify(unratedClass) }),
    'PUT /api/classes/CS639/goal': (r) => r.fulfill({ status: 500, contentType: 'application/json', body: JSON.stringify({ error: { code: 'server_error', message: 'Boom.' } }) }),
  })
  await page.goto('/classes/cs639')
  await page.getByRole('button', { name: 'B', exact: true }).click()
  await page.getByRole('button', { name: 'Save goal' }).click()
  await expect(page.getByText("Couldn't save your goal. Nothing changed. Try again.")).toBeVisible()
  await expect(page.getByRole('button', { name: 'B', exact: true })).toHaveAttribute('aria-pressed', 'true')
  await expect(page.getByRole('button', { name: 'Save goal' })).toBeEnabled()
})

// G1 review gaps: one request per save, the saved line names the letter that was sent, and the class
// list (reached without a reload) shows the saved goal.
test('Save goal: a double press and a letter clicked mid-save send one request for the first letter', async ({ page }) => {
  const puts: unknown[] = []
  let goal: { letter: string; pct: number } | null = null
  const rated = { label: 'On track', value: 0.8, previous: null, reason: null, student: null, blend: 0.8 }
  await serve(page, {
    'GET /api/classes': (r) => r.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify({ classes: [{ ...home.classes[0], key: 'CS639', code: 'COMPSCI639', goal, confidence: goal ? rated.blend : null, label: goal ? rated.label : null }] }) }),
    'GET /api/classes/CS639': (r) => r.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify({ ...unratedClass, goal, confidence: goal ? rated : null }) }),
    'PUT /api/classes/CS639/goal': async (r) => {
      puts.push(r.request().postDataJSON())
      await new Promise((done) => setTimeout(done, 600))
      goal = { letter: 'C', pct: 70 }
      return r.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify({ goal, confidence: rated }) })
    },
  })
  await page.goto('/classes/cs639')
  await page.getByRole('button', { name: 'C', exact: true }).click()
  await page.getByRole('button', { name: 'Save goal' }).dblclick()
  await page.getByRole('button', { name: 'A', exact: true }).click({ force: true }) // while saving
  await expect(page.getByRole('status').filter({ hasText: 'Saved.' })).toHaveText('Saved. COMPSCI639 is now rated against your C goal.')
  expect(puts).toEqual([{ letter: 'C' }])
  await expect(page.getByRole('button', { name: 'C', exact: true })).toHaveAttribute('aria-pressed', 'true')
  await expect(page.getByRole('button', { name: 'Save goal' })).toBeDisabled() // what is picked is what is saved
  await page.getByRole('navigation', { name: 'Breadcrumb' }).getByRole('link', { name: 'Classes' }).click()
  await expect(page.getByRole('link', { name: /COMPSCI639/ })).toContainText('Goal C · 70%')
})

test('a goal below C from an older record shows no pressed letter and keeps Save off until a pick', async ({ page }) => {
  await serve(page, {
    'GET /api/classes/CS639': (r) => r.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify({ ...unratedClass, goal: { letter: 'D', pct: 50 } }) }),
  })
  await page.goto('/classes/cs639')
  await expect(page.getByRole('heading', { name: 'Your goal for COMPSCI639' })).toBeVisible()
  for (const l of ['A', 'AB', 'B', 'BC', 'C']) await expect(page.getByRole('button', { name: l, exact: true })).toHaveAttribute('aria-pressed', 'false')
  await expect(page.getByRole('button', { name: 'Save goal' })).toBeDisabled()
  await page.getByRole('button', { name: 'BC', exact: true }).click()
  await expect(page.getByRole('button', { name: 'Save goal' })).toBeEnabled()
})

// A5: what was read from the syllabus, and the paste box for a class whose syllabus Runway cannot read.
const syllabusClass = (syllabus: Record<string, unknown>) => ({
  class: { key: 'STAT', code: 'STAT 301', name: 'Intro to Statistical Methods', instructor: 'Prof. Lee' },
  grade: { canvas: 84.6, forConfidence: 84.6, letter: 'B' },
  goal: { letter: 'AB', pct: 88 },
  confidence: { label: 'On track', value: 0.8, previous: null, reason: null, student: null, blend: 0.8 },
  finalNeeded: {}, why: [], standingNote: null, toStudy: [], comingUp: [],
  syllabus,
})
const readSyllabus = {
  status: 'ok',
  scale: { source: 'syllabus', cutoffs: [{ letter: 'A', minPct: 93 }, { letter: 'AB', minPct: 88 }, { letter: 'B', minPct: 83 }, { letter: 'C', minPct: 70 }] },
  standing: { letter: 'B', floorPct: 83, pointsAboveFloor: 1.6, nextLetter: 'AB', nextAtPct: 88, pointsToNext: 3.4 },
  groups: [{ name: 'Exams', weightPct: 60 }, { name: 'Homework', weightPct: 40 }],
  assessments: [{ name: 'Midterm 2', kind: 'exam', date: '2026-12-11' }],
  policies: [{ topic: 'late_work', quote: 'Late work loses 10% per day.' }],
  conflicts: [{ name: 'Midterm 2', syllabusDate: '2026-12-11', canvasDate: '2026-12-09', quote: 'Midterm 2: Dec 11' }],
  sources: ['STAT 301 Syllabus'], readAt: '2026-12-06T14:00:00+00:00',
}

test('the class page shows the syllabus as Runway read it: boundaries, weights, dates, policies', async ({ page }) => {
  await serve(page, { 'GET /api/classes/STAT': (r) => r.fulfill({ contentType: 'application/json', body: JSON.stringify(syllabusClass(readSyllabus)) }) })
  await page.goto('/classes/stat')
  const card = page.getByRole('region', { name: 'From your syllabus' })
  await expect(card).toContainText('B · you are here')
  await expect(card).toContainText('88% and up')
  await expect(card).toContainText('Your syllabus gave this scale.')
  await expect(card).toContainText('Exams')
  await expect(card).toContainText('60%')
  await expect(card).toContainText('Midterm 2')
  await expect(card).toContainText('Late work. “Late work loses 10% per day.”')
  await expect(card).toContainText('the syllabus says Fri Dec 11 and Canvas says Wed Dec 9. Runway keeps Canvas')
  await expect(card).toContainText('Read from STAT 301 Syllabus.')
  await expect(card.getByRole('textbox')).toHaveCount(0) // the paste box opens on request
})

test('a class with no syllabus read offers a paste box, and Send sends PUT /api/classes/STAT/syllabus', async ({ page }) => {
  let reads = 0
  await serve(page, {
    'GET /api/classes/STAT': (r) => { reads += 1; return r.fulfill({ contentType: 'application/json', body: JSON.stringify(syllabusClass({ ...readSyllabus, status: 'none', groups: [], assessments: [], policies: [], conflicts: [], sources: [] })) }) },
    'PUT /api/classes/STAT/syllabus': (r) => r.fulfill({ status: 202, contentType: 'application/json', body: JSON.stringify({ status: 'queued' }) }),
  })
  await page.goto('/classes/stat')
  const card = page.getByRole('region', { name: 'From your syllabus' })
  await expect(card).toContainText("Runway hasn't found a STAT 301 syllabus yet.")
  const send = card.getByRole('button', { name: 'Read my syllabus' })
  await expect(send).toBeDisabled()
  await card.getByRole('textbox', { name: 'Paste your STAT 301 syllabus' }).fill('Exams 60%. A 93-100.')
  const sent = page.waitForRequest((r) => r.method() === 'PUT' && r.url().endsWith('/api/classes/STAT/syllabus'))
  await send.click()
  const req = await sent
  expect(req.headers()['x-csrf-token']).toBe('tok_s5')
  expect(req.postDataJSON()).toEqual({ text: 'Exams 60%. A 93-100.' })
  await expect(card.getByRole('status')).toContainText('Saved. Runway is reading it')
  await expect.poll(() => reads, { timeout: 8000 }).toBeGreaterThan(1) // the class is fetched again after the read
})

test('a held syllabus says so and offers the paste box; a failed save says nothing changed', async ({ page }) => {
  await serve(page, {
    'GET /api/classes/STAT': (r) => r.fulfill({ contentType: 'application/json', body: JSON.stringify(syllabusClass({ ...readSyllabus, status: 'held', groups: [], assessments: [], policies: [], conflicts: [] })) }),
    'PUT /api/classes/STAT/syllabus': (r) => r.fulfill({ status: 500, contentType: 'application/json', body: JSON.stringify({ error: { code: 'server_error', message: 'x' } }) }),
  })
  await page.goto('/classes/stat')
  const card = page.getByRole('region', { name: 'From your syllabus' })
  await expect(card).toContainText('Runway held this syllabus')
  await card.getByRole('textbox').fill('hello')
  await card.getByRole('button', { name: 'Read my syllabus' }).click()
  await expect(card.getByRole('status')).toContainText("Couldn't save your syllabus. Nothing changed.")
})

test('a paste that was saved but could not be queued says it will be read at the next sync', async ({ page }) => {
  await serve(page, {
    'GET /api/classes/STAT': (r) => r.fulfill({ contentType: 'application/json', body: JSON.stringify(syllabusClass({ ...readSyllabus, status: 'none', groups: [], assessments: [], policies: [], conflicts: [], sources: [] })) }),
    'PUT /api/classes/STAT/syllabus': (r) => r.fulfill({ status: 202, contentType: 'application/json', body: JSON.stringify({ status: 'saved' }) }),
  })
  await page.goto('/classes/stat')
  const card = page.getByRole('region', { name: 'From your syllabus' })
  await card.getByRole('textbox').fill('Exams 60%.')
  await card.getByRole('button', { name: 'Read my syllabus' }).click()
  await expect(card.getByRole('status')).toContainText('Saved. Runway will read it at your next sync.')
})


test('a syllabus file Runway found but could not read is named, with the paste box offered', async ({ page }) => {
  await serve(page, {
    'GET /api/classes/STAT': (r) => r.fulfill({ contentType: 'application/json', body: JSON.stringify(syllabusClass({ ...readSyllabus, status: 'none', groups: [], assessments: [], policies: [], conflicts: [], sources: [], files: [{ name: 'Scanned syllabus.pdf', status: 'unsupported' }, { name: 'Syllabus.docx', status: 'ok' }] })) }),
  })
  await page.goto('/classes/stat')
  const card = page.getByRole('region', { name: 'From your syllabus' })
  await expect(card).toContainText('Runway found “Scanned syllabus.pdf” but could not read text in it')
  await expect(card).not.toContainText('Syllabus.docx')
  await expect(card.getByRole('textbox')).toBeVisible()
})

// G1 + A5: a class whose syllabus has its own boundaries offers only its own letters, with its own percents.
test('the goal card offers the letters on the class\'s own syllabus scale', async ({ page }) => {
  const scale = { source: 'syllabus', cutoffs: [{ letter: 'A', minPct: 94 }, { letter: 'B', minPct: 85 }, { letter: 'C', minPct: 72 }, { letter: 'D', minPct: 60 }] }
  let body: unknown = null
  await serve(page, {
    'GET /api/classes/CS639': (r) => r.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify({ ...unratedClass, syllabus: { status: 'ok', scale, standing: null, groups: [], assessments: [], policies: [], conflicts: [], sources: [], readAt: null } }) }),
    'PUT /api/classes/CS639/goal': (r) => { body = r.request().postDataJSON(); return r.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify({ goal: { letter: 'B', pct: 85 }, confidence: null }) }) },
  })
  await page.goto('/classes/cs639')
  const group = page.getByRole('group', { name: 'Goal for COMPSCI639' })
  await expect(group.getByRole('button')).toHaveText(['A', 'B', 'C'])
  await group.getByRole('button', { name: 'B', exact: true }).click()
  await expect(page.getByText('B means 85% or higher in the class.')).toBeVisible()
  await page.getByRole('button', { name: 'Save goal' }).click()
  await expect(page.getByText('is now rated against your B goal.')).toBeVisible()
  expect(body).toEqual({ letter: 'B' })
})

test('Week at a glance colours a real course by its stored colour, not grey, when its key is not a demo key', async ({ page }) => {
  // Real Canvas keys ("PSYCH202", "CS540") are not among the five demo keys; the lane must take the
  // course's stored `color` token from /api/classes (team check, Dec 5: real accounts showed all grey).
  const psych = { ...home.classes[0], key: 'PSYCH202', code: 'PSYCH 202', short: 'Intro Psychology', color: 'class-engl' }
  const due = new Date(Date.now() + 2 * 86_400_000).toISOString().slice(0, 10)
  const glance = {
    weekStart: today, weeks: [{ weekStart: today, label: 'This week' }],
    headline: { band: 'Normal', text: 'A normal week' }, summary: null,
    confidenceChips: [{ classKey: 'PSYCH202', name: 'PSYCH', label: 'On track' }],
    lanes: [{
      assessmentId: 'as_1', classKey: 'PSYCH202', name: 'PSYCH 202 Exam 2', short: 'Exam 2', label: 'On track',
      prepStartsOn: today, dueAt: `${due}T10:00:00+00:00`, startedBeforeWeek: false, endsAfterWeek: false, startsAheadDays: 2,
    }],
    overlap: [0, 1, 2, 3, 4, 5, 6].map((i) => ({ date: new Date(Date.now() + i * 86_400_000).toISOString().slice(0, 10), count: i < 3 ? 1 : 0, word: 'Calm' })),
    calendar: [],
  }
  const json = (r: Route, body: unknown) => r.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify(body) })
  await serve(page, {
    'GET /api/classes': (r) => json(r, { classes: [psych] }),
    'GET /api/plan/glance': (r) => json(r, glance),
  })
  await page.goto(`/plan/glance?week=${today}`)
  const lane = page.getByRole('listitem').filter({ hasText: 'PSYCH 202 Exam 2' })
  await expect(lane).toBeVisible()
  const engl = await page.evaluate(() => getComputedStyle(document.documentElement).getPropertyValue('--class-engl').trim())
  const toRgb = (hex: string) => `rgb(${[1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16)).join(', ')})`
  await expect(lane.locator('.dot').first()).toHaveCSS('background-color', toRgb(engl))
  await expect(page.getByRole('region', { name: 'Confidence by class' }).locator('.dot').first()).toHaveCSS('background-color', toRgb(engl))
})

test('two classes with the same prefix get their full codes on the chips, and a preview says where a prep start was', async ({ page }) => {
  // Dec 10, real account: two chips both read "COMPSCI", the preview line said "CS", and moving a prep start that
  // was already before this week changed nothing visible.
  const day = (n: number) => { const d = new Date(`${today}T12:00:00`); d.setDate(d.getDate() + n); return localIso(d) }
  const lane = (prep: number, label: string) => ({
    assessmentId: 'as_1', classKey: 'CS620', name: 'COMPSCI620 Final project deliverables', short: 'Final project due', label,
    prepStartsOn: day(prep), dueAt: `${day(4)}T16:00:00`, startedBeforeWeek: true, endsAfterWeek: false, startsAheadDays: 4 - prep,
  })
  const glance = (label: string, prep: number) => ({
    weekStart: today, weeks: [{ weekStart: today, label: 'This week' }],
    headline: { band: 'Normal', text: 'A normal week' }, summary: null,
    confidenceChips: [{ classKey: 'CS620', name: 'COMPSCI', label }, { classKey: 'CS639', name: 'COMPSCI', label: 'Strong' }],
    lanes: [lane(prep, label)],
    overlap: [0, 1, 2, 3, 4, 5, 6].map((i) => ({ date: day(i), count: 1, word: 'Calm' })),
    calendar: [],
  })
  const json = (r: Route, body: unknown) => r.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify(body) })
  await serve(page, {
    'GET /api/classes': (r) => json(r, { classes: [
      { ...home.classes[0], key: 'CS620', code: 'COMPSCI 620', color: 'class-cs' },
      { ...home.classes[0], key: 'CS639', code: 'COMPSCI 639', color: 'class-stat' },
    ] }),
    'GET /api/plan/glance': (r) => json(r, glance('Needs attention', -6)),
    'POST /api/plan/glance/preview': (r) => json(r, glance('On track', -4)),
  })
  await page.goto(`/plan/glance?week=${today}`)
  const chips = page.getByRole('region', { name: 'Confidence by class' })
  await expect(chips.getByRole('button', { name: /^COMPSCI 639 · Strong/ })).toBeVisible()
  await chips.getByRole('button', { name: /^COMPSCI 620 · Needs attention/ }).click()
  await expect(page.getByRole('status').filter({ hasText: "Preview only: COMPSCI 620 as On track. Your real plan doesn't change." })).toBeVisible()
  const was = new Date(`${day(-6)}T12:00:00`).toLocaleDateString('en-US', { weekday: 'short', month: 'short', day: 'numeric' }).replace(',', '')
  await expect(page.getByRole('listitem').filter({ hasText: 'COMPSCI620 Final project deliverables' })).toContainText(`On track · starts 8 days ahead`)
  await expect(page.getByRole('listitem').filter({ hasText: 'COMPSCI620 Final project deliverables' })).toContainText(`· was ${was}`)
  await chips.getByRole('button', { name: 'Reset' }).click()
  await expect(page.getByText(/· was /)).toHaveCount(0)
})

test('a long real assessment name wraps inside its due tile, which grows to fit it with the time inside', async ({ page }) => {
  // Hriday, Dec 6: "Final Project Submissions to Gradescope due" wrapped to three lines, its top was cut off
  // and "10 pm" fell out of the tile.
  const due = new Date(Date.now() + 2 * 86_400_000).toISOString().slice(0, 10)
  const name = 'Final Project Submissions to Gradescope'
  const glance = {
    weekStart: today, weeks: [{ weekStart: today, label: 'This week' }],
    headline: { band: 'Normal', text: 'A normal week' }, summary: null,
    confidenceChips: [{ classKey: 'CS407', name: 'COMPSCI', label: 'On track' }],
    lanes: [{
      assessmentId: 'as_1', classKey: 'CS407', name: `COMPSCI407 ${name}`, short: `${name} due`, label: 'On track',
      prepStartsOn: today, dueAt: `${due}T22:00:00+00:00`, startedBeforeWeek: false, endsAfterWeek: false, startsAheadDays: 2,
    }],
    overlap: [0, 1, 2, 3, 4, 5, 6].map((i) => ({ date: new Date(Date.now() + i * 86_400_000).toISOString().slice(0, 10), count: i < 3 ? 1 : 0, word: 'Calm' })),
    calendar: [],
  }
  const json = (r: Route, body: unknown) => r.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify(body) })
  await serve(page, {
    'GET /api/classes': (r) => json(r, { classes: [{ ...home.classes[0], key: 'CS407', code: 'COMPSCI407', color: 'class-cs' }] }),
    'GET /api/plan/glance': (r) => json(r, glance),
  })
  await page.goto(`/plan/glance?week=${today}`)
  const tile = page.locator('[data-due-tile]')
  await expect(tile).toContainText(`${name} due`)
  // The tile grows to fit the whole name: every line and the time sit inside it, and the lane row grows with it.
  const fit = await tile.evaluate((el) => {
    const box = el.getBoundingClientRect()
    const row = el.parentElement!.getBoundingClientRect()
    const inside = [...el.children].filter((c) => !c.classList.contains('sr-only')).map((c) => {
      const r = c.getBoundingClientRect()
      return r.top >= box.top - 0.5 && r.bottom <= box.bottom + 0.5
    })
    return { inside, inRow: box.top >= row.top - 0.5 && box.bottom <= row.bottom + 0.5, grew: box.height > 44 }
  })
  expect(fit).toEqual({ inside: [true, true], inRow: true, grew: true })
})

test('long deadline names wrap inside the Plan grid instead of spilling above it, and the week arrows ask for ?week=', async ({ page }) => {
  // Hriday, Dec 7: "Milestone 3 and 4 Individual Contributions Report" ran out of the top of the grid card.
  const monday = (() => { const d = new Date(); d.setDate(d.getDate() - ((d.getDay() + 6) % 7)); return d.toISOString().slice(0, 10) })()
  const long = { ...plan, weekStart: monday, deadlines: [
    { title: 'Milestone 3 and 4 Individual Contributions Report', dueAt: `${monday}T23:59:00`, classKey: 'STAT' },
    { title: 'Quiz 8 - Covers all modules (Proctored with Honorlock)', dueAt: `${monday}T23:59:00`, classKey: 'STAT' },
  ], blocks: [{ id: 'b1', classKey: 'STAT', title: 'Review', startsAt: `${monday}T10:00:00`, endsAt: `${monday}T12:00:00`, done: false, forItem: null, why: { text: 'x', state: 'ai' } }] }
  const asked: string[] = []
  await serve(page, {
    'GET /api/plan': (r) => { asked.push(new URL(r.request().url()).search); return r.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify(long) }) },
  })
  await page.goto('/plan')
  const grid = page.getByRole('region', { name: /^Week grid/ })
  const chip = grid.getByText('Quiz 8 - Covers all modules (Proctored with Honorlock)')
  await expect(chip).toBeVisible()
  const [g, c] = [await grid.boundingBox(), await chip.boundingBox()]
  expect(c!.y).toBeGreaterThanOrEqual(g!.y)
  await page.getByRole('button', { name: 'Next week' }).click()
  await expect.poll(() => asked.some((q) => /^\?week=\d{4}-\d{2}-\d{2}$/.test(q))).toBe(true)
})

// Local calendar date: toISOString() is UTC and lands on the wrong day in the evening in the US.
const localIso = (d: Date) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`
const mondayOfToday = () => { const d = new Date(); d.setDate(d.getDate() - ((d.getDay() + 6) % 7)); return localIso(d) }
const block = (id: string, day: string, from: number, to: number) => ({
  id, classKey: 'STAT', title: 'Final Project', startsAt: `${day}T${String(from).padStart(2, '0')}:00:00`, endsAt: `${day}T${String(to).padStart(2, '0')}:00:00`,
  done: false, forItem: { title: 'Final Project', dueAt: `${day}T23:59:00` }, why: { text: 'It is due soon.', state: 'ai' },
})

test('back-to-back sessions of one item are numbered, and a cut line with no "moved" part has no dangling "Moved:"', async ({ page }) => {
  // Hriday, Dec 8: one assignment showed three times in a row and read as a duplicate; the banner ended "Moved:".
  const monday = mondayOfToday()
  const week = { ...plan, weekStart: monday, blocks: [block('b1', monday, 8, 10), block('b2', monday, 10, 12), block('b3', monday, 12, 14)], deadlines: [],
    notEverythingFits: { cut: '1.25 h of Final Project prep, because there is no free 30-minute slot.', moved: '' } }
  await serve(page, { 'GET /api/plan': (r) => r.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify(week) }) })
  await page.goto('/plan')
  await expect(page.getByRole('button', { name: /^STAT · Final Project, 8–10 · 1 of 3, / })).toBeVisible()
  await expect(page.getByRole('button', { name: /^STAT · Final Project, 12–2 · 3 of 3, / })).toBeVisible()
  const banner = page.getByRole('region', { name: 'Not everything fits this week' })
  await expect(banner).toContainText('Cut: 1.25 h of Final Project prep')
  await expect(banner).not.toContainText('Moved')
})

test('an undone Study Buddy cancellation in Updates offers "Bring it back…", which sends revert-date with confirm', async ({ page }) => {
  // Dec 10: after Undo only "Redo" showed, so a cancelled exam could not come back from the screen.
  const cancel = (state: string) => ({
    ...changeCard(state), id: 'dc_34', classKey: 'GEOSCI', title: 'Final Exam cancelled', quote: null,
    changed: '4 GEOSCI study blocks removed.', effects: ['Exam: cancelled (was Wed Dec 16)'],
    actions: state === 'reverted' ? ['redo_all', 'see_source'] : ['redo_plan', 'revert_date', 'see_source'],
    date: { item: 'GEOSCI331 Final Exam', from: '2026-12-16T23:59:00-06:00', to: '2026-12-16T23:59:00-06:00' },
  })
  let card = cancel('undone')
  const sent: unknown[] = []
  await serve(page, {
    'GET /api/notifications': (r) => r.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify({ items: new URL(r.request().url()).searchParams.get('tab') === 'updates' ? [card] : [], counts: { needsYou: 0, updates: 1 } }) }),
    'POST /api/decisions/dc_34/revert-date': (r) => {
      sent.push(r.request().postDataJSON())
      card = cancel('reverted')
      return r.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify({ card, planVersion: 'v20' }) })
    },
  })
  await page.goto('/notifications')
  await page.getByRole('tab', { name: /Updates/ }).click()
  const list = page.getByRole('region', { name: 'Updates' })
  await expect(list.getByRole('button', { name: 'Redo' })).toBeVisible()
  await list.getByRole('button', { name: 'Bring it back…' }).click()
  const dialog = page.getByRole('dialog', { name: 'Bring back Final Exam?' })
  await expect(dialog).toHaveAccessibleDescription(/would be due again on Wed Dec 16/)
  await dialog.getByRole('button', { name: 'Yes, bring it back' }).click()
  await expect(page.getByRole('dialog')).toHaveCount(0)
  await expect(list).toContainText("Brought back. It's due again and in your plan.")
  await expect(list.getByRole('button', { name: 'Bring it back…' })).toHaveCount(0)
  expect(sent).toEqual([{ confirm: true }])
})

test('Pick a time sends the chosen start with its time zone to the move endpoint, and shows a refusal in plain words', async ({ page }) => {
  // Dec 10: "make it so I can choose where to put it". The planner already had POST /api/plan/blocks/{id}/move.
  // Next week, so every time offered is still ahead whatever day the test runs.
  const next = new Date(`${mondayOfToday()}T12:00:00`); next.setDate(next.getDate() + 7)
  const monday = localIso(next)
  const d = (n: number) => { const t = new Date(`${monday}T12:00:00`); t.setDate(t.getDate() + n); return localIso(t) }
  const blk = { ...block('b1', d(6), 8, 10), forItem: { title: 'Final Project', dueAt: `${d(6)}T23:59:00` } }
  const week = { ...plan, weekStart: monday, blocks: [blk], deadlines: [] }
  const sent: unknown[] = []
  let refuse = true
  await serve(page, {
    'GET /api/plan': (r) => r.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify(week) }),
    'GET /api/plan/free-slots': (r) => r.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify({ weekStart: monday, slots: [{ startsAt: `${d(6)}T13:00:00-06:00`, endsAt: `${d(6)}T16:00:00-06:00`, hours: 3 }] }) }),
    'POST /api/plan/blocks/b1/move': (r) => {
      sent.push(r.request().postDataJSON())
      if (refuse) { refuse = false; return r.fulfill({ status: 409, contentType: 'application/json', body: JSON.stringify({ error: { code: 'slot_unavailable', message: 'That day already has 6 h of study, your daily limit.', requestId: 'x' } }) }) }
      return r.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify({ plan: week, planVersion: 'v16' }) })
    },
  })
  await page.goto(`/plan?week=${monday}`)
  await page.getByRole('button', { name: /^STAT · Final Project, 8–10/ }).click()
  const drawer = page.getByRole('dialog')
  await drawer.getByRole('button', { name: 'Pick a time' }).click()
  // A 3 h slot fits the 2 h block at 1 pm and 2 pm, not 3 pm.
  await expect(drawer.getByRole('button', { name: /^Move to .* at (1|2):00 pm$/ })).toHaveCount(2)
  await drawer.getByRole('button', { name: /at 1:00 pm$/ }).click()
  await expect(drawer.getByRole('alert')).toHaveText('That day already has 6 h of study, your daily limit. Pick another time.')
  await drawer.getByRole('button', { name: /at 2:00 pm$/ }).click()
  await expect(page.getByRole('dialog')).toHaveCount(0)
  expect(sent).toEqual([{ startsAt: `${d(6)}T13:00:00-06:00` }, { startsAt: `${d(6)}T14:00:00-06:00` }])
})

test('"See free time" lists free hours read-only, and says when the daily limit caused the cut', async ({ page }) => {
  // Dec 10: the button read "Add time back" but cannot add anything, and free hours don't help a cut
  // caused by the daily study limit (the planner's line ends "your daily limit.").
  const monday = mondayOfToday()
  const capped = { ...plan, weekStart: monday, blocks: [block('b1', monday, 8, 10)],
    notEverythingFits: { cut: '0.75 h of Final Project prep, because the days before it is due already have 6 h of study, your daily limit.', moved: '' } }
  await serve(page, {
    'GET /api/plan': (r) => r.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify(capped) }),
    'GET /api/plan/free-slots': (r) => r.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify({ slots: [{ startsAt: `${monday}T14:00:00`, endsAt: `${monday}T22:00:00`, hours: 8 }] }) }),
  })
  await page.goto('/plan')
  const banner = page.getByRole('region', { name: 'Not everything fits this week' })
  await expect(banner.getByRole('button', { name: 'Add time back' })).toHaveCount(0)
  await banner.getByRole('button', { name: 'See free time' }).click()
  const dialog = page.getByRole('dialog', { name: 'Free time this week' })
  await expect(dialog).toHaveAccessibleDescription(/already have your daily limit of study/)
  await expect(dialog.getByRole('list', { name: 'Free slots' }).getByRole('listitem')).toHaveCount(1)
  await expect(dialog.getByRole('list', { name: 'Free slots' }).getByRole('button')).toHaveCount(0)
})

test('a past week with deadlines but no study blocks still shows the due tiles, not "Nothing is planned"', async ({ page }) => {
  // Going back through the weeks: the plan is future-only, but what was due must stay visible.
  const monday = mondayOfToday()
  const past = new Date(`${monday}T12:00:00`); past.setDate(past.getDate() - 14)
  const pastMonday = localIso(past)
  const week = { ...plan, weekStart: pastMonday, blocks: [], deadlines: [{ title: 'Quiz 3', dueAt: `${pastMonday}T23:59:00`, classKey: 'STAT' }] }
  await serve(page, { 'GET /api/plan': (r) => r.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify(new URL(r.request().url()).searchParams.get('week') ? week : { ...plan, weekStart: monday }) }) })
  await page.goto(`/plan?week=${pastMonday}`)
  const grid = page.getByRole('region', { name: /^Week grid/ })
  await expect(grid.getByText('Quiz 3')).toBeVisible()
  await expect(page.getByText(/Nothing is planned|This week is over/)).toHaveCount(0)
})

test('Canvas files in Settings sends PATCH /api/settings with canvasFiles, then maxFileMb', async ({ page }) => {
  let settings = {
    autonomy: 'do_and_tell', plainBackdrop: false, canvasFiles: 'syllabus', maxFileMb: 10,
    canvas: { host: 'canvas.example.edu', lastSyncAt: null }, stored: [], provider: { name: 'Gemini on Vertex AI', note: null },
  }
  const bodies: unknown[] = []
  await serve(page, {
    'GET /api/settings': (r) => r.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify(settings) }),
    'GET /api/extension/devices': (r) => r.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify({ devices: [] }) }),
    'PATCH /api/settings': (r) => {
      const body = r.request().postDataJSON() as Record<string, unknown>
      bodies.push(body)
      settings = { ...settings, ...body } as typeof settings
      return r.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify(settings) })
    },
  })
  await page.goto('/settings/connections')
  const card = page.getByRole('region', { name: 'Canvas files' })
  await card.getByRole('radio', { name: 'Syllabus and course files' }).click()
  await expect(card.getByTestId('files-status')).toHaveText('Saved.')
  await card.getByRole('radio', { name: '2 MB' }).click()
  await expect(card.getByRole('radio', { name: '2 MB' })).toHaveAttribute('aria-checked', 'true')
  expect(bodies).toEqual([{ canvasFiles: 'course_files' }, { maxFileMb: 2 }])
})

test('Join sends the code and the new account to POST /api/invites/{code}/accept, then opens /supporter', async ({ page }) => {
  let signedIn = false
  const supporterMe = { user: { id: 'u_9', name: 'Pat Okafor', initials: 'PO', role: 'supporter', timezone: 'UTC' }, csrfToken: 'tok_j', sync: { state: 'synced', lastSyncAt: null }, needsYouCount: 0 }
  await serve(page, {
    'GET /api/auth/me': (r) => (signedIn ? r.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify(supporterMe) }) : r.fulfill({ status: 401, contentType: 'application/json', body: JSON.stringify({ error: { code: 'not_signed_in', message: 'Sign in.' } }) })),
    'POST /api/invites/K7QM4-XPA9R/accept': (r) => {
      signedIn = true
      return r.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify({ user: { id: 'u_9', name: 'Pat Okafor', initials: 'PO', role: 'supporter' }, student: { name: 'Test Student' } }) })
    },
    'GET /api/supporter/students': (r) => r.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify({ supporter: { name: 'Pat Okafor', role: 'Parent' }, students: [] }) }),
  })
  await page.goto('/join')
  await page.getByRole('textbox', { name: 'Code' }).fill('k7qm4 xpa9r')
  await page.getByLabel('Your name').fill('Pat Okafor')
  await page.getByLabel('Your email').fill('pat@example.com')
  await page.getByLabel('Password').fill('long enough')
  const sent = page.waitForRequest((r) => r.method() === 'POST' && r.url().endsWith('/api/invites/K7QM4-XPA9R/accept'))
  await page.getByRole('button', { name: 'Create account and join' }).click()
  expect((await sent).postDataJSON()).toEqual({ name: 'Pat Okafor', email: 'pat@example.com', password: 'long enough' })
  await expect(page).toHaveURL(/\/supporter$/)
  await expect(page.getByText("You can now see Test Student's summary.")).toBeVisible()
})

test('Create code shows the code the server returned, never a made-up one', async ({ page }) => {
  const sharing = { supporters: [], pendingInvites: [], viewLog: [], neverShareable: ['Study Buddy chats', 'instructor feedback', 'emails'] }
  await serve(page, {
    'GET /api/sharing': (r) => r.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify(sharing) }),
    'POST /api/sharing/invites': (r) => r.fulfill({ status: 201, contentType: 'application/json', body: JSON.stringify({ invite: { id: 'inv_4', email: null, relationship: 'Parent', scopes: ['status'], code: 'K7QM4-XPA9R', link: 'https://runway.example/join/K7QM4-XPA9R', expiresAt: '2026-12-17T09:00:00+00:00' } }) }),
  })
  await page.goto('/settings')
  const sent = page.waitForRequest((r) => r.method() === 'POST' && r.url().endsWith('/api/sharing/invites'))
  await page.getByRole('button', { name: 'Create code' }).click()
  expect((await sent).postDataJSON()).toEqual({ email: null, relationship: 'Parent', scopes: ['status'] })
  await expect(page.getByTestId('invite-code')).toHaveText('K7QM4-XPA9R')
  await expect(page.getByText('It works once, until Thu Dec 17.', { exact: false })).toBeVisible()
})
