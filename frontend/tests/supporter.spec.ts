import { expect, test, type Page } from '@playwright/test'

/** Demo-only switches read by src/data (never used by the real API). Supporter pages need role 'supporter'. */
async function demo(page: Page, flags: Record<string, unknown> = {}) {
  await page.addInitScript((f) => sessionStorage.setItem('runway.demo', JSON.stringify(f)), { role: 'supporter', ...flags })
}

const card = (page: Page, name: string) => page.getByRole('article').filter({ has: page.getByRole('heading', { name }) })

test('roster: one card per student, with only what each shares', async ({ page }) => {
  await demo(page)
  await page.goto('/supporter')
  await expect(page.getByRole('heading', { level: 1, name: 'Students who share with you' })).toBeVisible()
  await expect(page.getByText('Kelly Brooks · Academic advisor')).toBeVisible()
  await expect(page.getByText('Three students. You see only what each one chose to share.')).toBeVisible()
  await expect(page.getByRole('article')).toHaveCount(3)

  const maya = card(page, 'Maya Okafor')
  await expect(maya).toContainText('Junior · Statistics')
  await expect(maya).toContainText('Updated today 9:12 am')
  await expect(maya.getByRole('list', { name: 'Classes by status' }).getByRole('listitem')).toHaveText(['4 On track', '1 Needs attention'])
  await expect(maya.getByRole('list', { name: 'Busy weeks' }).getByRole('listitem')).toHaveText(['This week · Normal', 'Dec 7 · Heavy', 'Dec 14 · Crunch'])
  await expect(maya.getByText('Dec 14 · Crunch')).toHaveCSS('color', 'rgb(179, 17, 46)')
  await expect(maya).toContainText('Shares: Status, schedule. Not shared: grades.')

  await expect(card(page, 'Jordan Pierce')).toContainText('Updated yesterday')
  await expect(card(page, 'Jordan Pierce')).toContainText('Shares: Status. Not shared: schedule, grades.')
  await expect(page.getByText("Supporters can't change a student's plan or settings. Students see every time you open their summary.")).toBeVisible()
  await expect(page.getByText('%')).toHaveCount(0)
})

test('the whole card opens the summary', async ({ page }) => {
  await demo(page)
  await page.goto('/supporter')
  const box = await card(page, 'Maya Okafor').boundingBox()
  if (!box) throw new Error('no card')
  await page.mouse.click(box.x + box.width / 2, box.y + box.height - 30)
  await expect(page).toHaveURL(/\/supporter\/students\/st_maya$/)
  await expect(page.getByRole('heading', { level: 1, name: "How Maya's term is going" })).toBeVisible()
})

test('keyboard: Tab reaches a card, the card shows the focus ring, Enter opens it', async ({ page }) => {
  await demo(page)
  await page.goto('/supporter')
  const link = page.getByRole('link', { name: 'Maya Okafor' })
  for (let i = 0; i < 6 && !(await link.evaluate((el) => el === document.activeElement)); i++) await page.keyboard.press('Tab')
  await expect(link).toBeFocused()
  await expect(card(page, 'Maya Okafor')).toHaveCSS('outline-style', 'solid')
  await page.keyboard.press('Enter')
  await expect(page).toHaveURL(/\/supporter\/students\/st_maya$/)
})

test('summary: brief with data chips, label words only, shares capsule', async ({ page }) => {
  await demo(page)
  await page.goto('/supporter/students/st_maya')
  await expect(page.getByText('Shared by Maya · updated today 9:12 am')).toBeVisible()
  await expect(page.getByText('Maya shares: status, schedule. Not shared: grades.')).toBeVisible()
  const help = page.getByRole('region', { name: 'Finals week, Dec 14–18, is her busiest stretch' })
  await expect(help).toContainText('HOW YOU CAN HELP')
  await expect(help).toContainText('Maya has four finals in four days 4 finals · Dec 15–18.')
  await expect(help.getByRole('listitem')).toHaveCount(3)
  await expect(help).toContainText('Written by Runway from what Maya shares.')
  const classes = page.getByRole('region', { name: 'Classes' }).getByRole('listitem')
  await expect(classes).toHaveText(['STAT 301On track', 'ENGL 201Needs attention', 'MATH 340Strong', 'COMP SCI 400On track', 'ECON 101On track'])
  await expect(page.getByText('%')).toHaveCount(0)
  await expect(page.getByRole('region', { name: 'Busy weeks ahead' }).getByRole('listitem')).toHaveText(['This week · Normal', 'Dec 7 · Heavy', 'Dec 14 · Crunch'])
  await expect(page.getByText("You can't change Maya's plan or settings. Maya sees when you open this page.")).toBeVisible()
  await page.getByRole('link', { name: 'All students' }).click()
  await expect(page).toHaveURL(/\/supporter$/)
})

test('grades appear only when the student shares them', async ({ page }) => {
  await demo(page, { supporterGrades: true })
  await page.goto('/supporter/students/st_maya')
  await expect(page.getByText('Maya shares: status, schedule, grades.')).toBeVisible()
  await expect(page.getByText('Not shared')).toHaveCount(0)
  await expect(page.getByRole('region', { name: 'Classes' }).getByRole('listitem').first()).toHaveText('STAT 301On track · 83.1%')
})

test('a student who shares only status: the capsule says what is not shared', async ({ page }) => {
  await demo(page)
  await page.goto('/supporter/students/st_jordan')
  await expect(page.getByText('Jordan shares: status. Not shared: schedule, grades.')).toBeVisible()
  await expect(page.getByLabel('Leave Jordan a note')).toBeVisible()
})

test('Send note: checks for text, sends, clears and confirms', async ({ page }) => {
  await demo(page)
  await page.goto('/supporter/students/st_maya')
  const note = page.getByLabel('Leave Maya a note')
  await page.getByRole('button', { name: 'Send note' }).click()
  await expect(page.getByText('Write a note for Maya first.')).toBeVisible()
  await expect(note).toHaveAttribute('aria-invalid', 'true')
  await note.fill('Good luck on Friday!')
  await expect(page.getByText('Write a note for Maya first.')).toHaveCount(0)
  await page.getByRole('button', { name: 'Send note' }).click()
  await expect(page.getByRole('status').filter({ hasText: 'Note sent. Maya will see it in Updates.' })).toBeVisible()
  await expect(note).toHaveValue('')
})

test('Send note failure keeps the text and says so', async ({ page }) => {
  await demo(page, { fail: 'note' })
  await page.goto('/supporter/students/st_maya')
  const note = page.getByLabel('Leave Maya a note')
  await note.fill('Thinking of you this week.')
  await page.getByRole('button', { name: 'Send note' }).click()
  await expect(page.getByRole('alert')).toHaveText("Couldn't send your note. Try again.")
  await expect(note).toHaveValue('Thinking of you this week.')
})

test('AI brief unavailable: a plain line, the rest still shows', async ({ page }) => {
  await demo(page, { basic: true })
  await page.goto('/supporter/students/st_maya')
  await expect(page.getByRole('heading', { level: 2, name: 'What Maya shares' })).toBeVisible()
  await expect(page.getByText("Runway's written summary isn't available right now.")).toBeVisible()
  await expect(page.getByRole('region', { name: 'Classes' }).getByRole('listitem')).toHaveCount(5)
})

test('a student who no longer shares: summary not available', async ({ page }) => {
  await demo(page)
  await page.goto('/supporter/students/st_nobody')
  await expect(page.getByRole('heading', { level: 1, name: "This summary isn't available" })).toBeVisible()
})

test('roster load failure and empty roster', async ({ page }) => {
  await demo(page, { fail: 'roster' })
  await page.goto('/supporter')
  await expect(page.getByRole('alert')).toHaveText("Couldn't load the students who share with you. Try again.", { timeout: 5000 })
  await expect(page.getByRole('button', { name: 'Try again' })).toBeVisible()
})

test('nobody shares yet: a plain line', async ({ page }) => {
  await demo(page, { noStudents: true })
  await page.goto('/supporter')
  await expect(page.getByText('No students share with you yet.')).toBeVisible()
  await expect(page.getByRole('article')).toHaveCount(0)
})

test('roles: a supporter cannot open student pages, a student cannot open supporter pages', async ({ page }) => {
  await demo(page)
  for (const path of ['/', '/plan', '/settings']) {
    await page.goto(path)
    await expect(page).toHaveURL(/\/supporter$/)
  }
  await expect(page.getByRole('navigation', { name: 'Main' })).toHaveCount(0)
})

test('a student who opens /supporter goes to Home', async ({ page }) => {
  await page.goto('/supporter/students/st_maya')
  await expect(page).toHaveURL(/\/$/)
  await expect(page.getByRole('navigation', { name: 'Main' })).toBeVisible()
})

test('demo sign-in as the advisor opens the roster; Sign out returns to sign in', async ({ page }) => {
  await page.addInitScript(() => sessionStorage.setItem('runway.demo', JSON.stringify({ signedOut: true })))
  await page.goto('/login')
  await page.getByLabel('Email').fill('advisor@example.com')
  await page.getByLabel('Password').fill('demo-password-1')
  await page.getByRole('button', { name: 'Sign in' }).click()
  await expect(page).toHaveURL(/\/supporter$/)
  await expect(page.getByRole('img', { name: 'Kelly Brooks' })).toHaveText('KB')
  await page.getByRole('button', { name: 'Sign out' }).click()
  await expect(page).toHaveURL(/\/login$/)
})

test('supporter pages render without console errors', async ({ page }) => {
  const errors: string[] = []
  page.on('console', (m) => m.type() === 'error' && errors.push(m.text()))
  page.on('pageerror', (e) => errors.push(String(e)))
  await demo(page)
  await page.goto('/supporter')
  await expect(page.getByRole('article')).toHaveCount(3)
  await page.goto('/supporter/students/st_priya')
  await expect(page.getByRole('heading', { level: 1, name: "How Priya's term is going" })).toBeVisible()
  expect(errors).toEqual([])
})
