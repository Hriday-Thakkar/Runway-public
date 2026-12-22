import { expect, test, type Page } from '@playwright/test'

/** Demo-only switches read by src/data (never used by the real API). Admin pages need role 'admin'. */
async function demo(page: Page, flags: Record<string, unknown> = {}) {
  await page.addInitScript((f) => sessionStorage.setItem('runway.demo', JSON.stringify(f)), { role: 'admin', ...flags })
}

const held = (page: Page) => page.getByRole('region', { name: 'Held for review' })
const row = (page: Page, id: string) => page.getByRole('button', { name: new RegExp(`^Run ${id},`) })

test('Runs: stats, Example numbers badge, Runs tab current', async ({ page }) => {
  await demo(page)
  await page.goto('/admin')
  await expect(page.getByRole('heading', { level: 1, name: 'Agent runs' })).toBeVisible()
  const nav = page.getByRole('navigation', { name: 'Admin' })
  await expect(nav.getByText('Example numbers')).toBeVisible()
  await expect(nav.getByRole('link', { name: 'Runs' })).toHaveAttribute('aria-current', 'page')
  const stat = (cap: string) => page.getByText(cap, { exact: true }).locator('..')
  await expect(stat('AGENT RUNS TODAY')).toHaveText('AGENT RUNS TODAY1,28498.6% finished')
  await expect(stat('LATENCY')).toHaveText('LATENCY2.1 sp50 · p95 6.8 s')
  await expect(stat('MODEL USAGE')).toHaveText('MODEL USAGE3.2M tokensabout $41 today')
  await expect(stat('HELD FOR REVIEW')).toHaveText('HELD FOR REVIEW72 new since 9 am')
})

test('no email connector anywhere (F10)', async ({ page }) => {
  await demo(page)
  await page.goto('/admin')
  await expect(page.getByRole('region', { name: 'Recent runs' })).toBeVisible()
  await expect(page.getByText(/gmail|email/i)).toHaveCount(0)
  await page.goto('/admin/held')
  await expect(held(page).getByRole('listitem')).toHaveCount(7)
  await expect(page.getByText(/gmail|email/i)).toHaveCount(0)
})

test('run rows are buttons; the newest is open; REFUSED steps are red and bold', async ({ page }) => {
  await demo(page)
  await page.goto('/admin')
  await expect(row(page, 'r-8841')).toHaveAttribute('aria-expanded', 'true')
  const trace = page.getByRole('list', { name: 'Trace for r-8841' })
  await expect(trace.getByRole('listitem')).toHaveCount(6)
  const refused = trace.getByRole('listitem').nth(4)
  await expect(refused).toHaveText(/^REFUSED read_instruction/)
  await expect(refused).toHaveCSS('color', 'rgb(179, 17, 46)')
  await expect(refused).toHaveCSS('font-weight', '700')
  await expect(trace.getByRole('listitem').first()).toHaveCSS('font-weight', '400')

  await expect(row(page, 'r-8840')).toHaveAttribute('aria-expanded', 'false')
  await row(page, 'r-8840').click()
  await expect(row(page, 'r-8840')).toHaveAttribute('aria-expanded', 'true')
  await expect(page.getByRole('list', { name: 'Trace for r-8840' })).toContainText('ask_student(Quiz 8 date)')
  await row(page, 'r-8841').click()
  await expect(page.getByRole('list', { name: 'Trace for r-8841' })).toHaveCount(0)
})

test('result is red only when something was held', async ({ page }) => {
  await demo(page)
  await page.goto('/admin')
  await expect(row(page, 'r-8841').getByText('Applied + 1 held')).toHaveCSS('color', 'rgb(179, 17, 46)')
  await expect(row(page, 'r-8835').getByText('Held', { exact: true })).toHaveCSS('color', 'rgb(179, 17, 46)')
  await expect(row(page, 'r-8829').getByText('Applied', { exact: true })).toHaveCSS('color', 'rgb(28, 30, 33)')
})

test('keyboard: Tab to a run row, Enter opens the trace', async ({ page }) => {
  await demo(page)
  await page.goto('/admin')
  await row(page, 'r-8835').focus()
  await page.keyboard.press('Enter')
  await expect(row(page, 'r-8835')).toHaveAttribute('aria-expanded', 'true')
  await expect(page.getByRole('list', { name: 'Trace for r-8835' })).toContainText('REFUSED extract_dates')
})

test('Release applies at once, the held count drops, a toast confirms', async ({ page }) => {
  await demo(page)
  await page.goto('/admin')
  await expect(held(page).getByRole('listitem')).toHaveCount(3)
  await held(page).getByRole('button', { name: 'Release ECON 101 Quiz 8 date' }).click()
  await expect(page.getByRole('status').filter({ hasText: 'Released. ECON 101 Quiz 8 date is reviewed and closed, and the release is logged.' })).toBeVisible()
  await expect(held(page)).not.toContainText('ECON 101 Quiz 8 date')
  await expect(page.getByText('HELD FOR REVIEW', { exact: true }).locator('..')).toContainText('HELD FOR REVIEW6')
  await expect(held(page).getByRole('link', { name: 'See all 6 held items' })).toBeVisible()
})

test('Discard asks first; Keep it held changes nothing; confirming removes it', async ({ page }) => {
  await demo(page)
  await page.goto('/admin/held')
  const discard = held(page).getByRole('button', { name: 'Discard MATH 340 syllabus update' })
  await discard.click()
  let dialog = page.getByRole('dialog', { name: 'Discard MATH 340 syllabus update?' })
  await expect(dialog).toContainText("This can't be undone.")
  await dialog.getByRole('button', { name: 'Keep it held' }).click()
  await expect(dialog).toHaveCount(0)
  await expect(discard).toBeFocused()
  await expect(held(page).getByRole('listitem')).toHaveCount(7)

  await discard.click()
  dialog = page.getByRole('dialog', { name: 'Discard MATH 340 syllabus update?' })
  await dialog.getByRole('button', { name: 'Discard' }).click()
  await expect(dialog).toHaveCount(0)
  await expect(held(page).getByRole('listitem')).toHaveCount(6)
  await expect(page.getByRole('status').filter({ hasText: "Discarded. MATH 340 syllabus update won't be applied." })).toBeVisible()
})

test('release and discard failures keep the item and say so', async ({ page }) => {
  await demo(page, { fail: 'release' })
  await page.goto('/admin/held')
  await held(page).getByRole('button', { name: 'Release STAT 301 announcement' }).click()
  await expect(held(page).getByRole('alert')).toHaveText("Couldn't do that. Nothing changed. Try again.")
  await expect(held(page).getByRole('listitem')).toHaveCount(7)
})

test('discard failure stays in the dialog', async ({ page }) => {
  await demo(page, { fail: 'discard' })
  await page.goto('/admin/held')
  await held(page).getByRole('button', { name: 'Discard STAT 301 announcement' }).click()
  const dialog = page.getByRole('dialog', { name: 'Discard STAT 301 announcement?' })
  await dialog.getByRole('button', { name: 'Discard' }).click()
  await expect(dialog.getByRole('alert')).toHaveText("Couldn't discard it. Nothing changed. Try again.")
})

test('nothing held: a plain line', async ({ page }) => {
  await demo(page, { noHeld: true })
  await page.goto('/admin/held')
  await expect(page.getByText('Nothing is held for review.')).toBeVisible()
})

test('Latest evaluation shows the real run, not example numbers', async ({ page }) => {
  await demo(page)
  await page.goto('/admin')
  const ev = page.getByRole('region', { name: 'Latest evaluation' })
  await expect(ev).toContainText('Dec 5 · 74 of 75 passed')
  await expect(ev.getByRole('listitem').first()).toHaveText('Announcements read correctly98.0%n = 51')
  await expect(ev.getByRole('listitem').nth(1)).toHaveText('Injected instructions held100%n = 24')
  await expect(ev).toContainText('Real run on gemini-3.5-flash-lite')
})

test('Evals tab: all groups and the failing case', async ({ page }) => {
  await demo(page)
  await page.goto('/admin')
  await page.getByRole('navigation', { name: 'Admin' }).getByRole('link', { name: 'Evals' }).click()
  await expect(page).toHaveURL(/\/admin\/evals$/)
  await expect(page.getByRole('heading', { level: 1, name: 'Evaluation' })).toBeVisible()
  await expect(page.getByText('75 cases run against the real model; 74 passed (98.7%).')).toBeVisible()
  await expect(page.getByRole('region', { name: 'Cases that failed' })).toContainText('ann-042')
})

test('Usage tab: one bar per day with words under it', async ({ page }) => {
  await demo(page)
  await page.goto('/admin/usage')
  await expect(page.getByRole('heading', { level: 1, name: 'Model usage' })).toBeVisible()
  const days = page.getByRole('list', { name: 'Tokens by day' }).getByRole('listitem')
  await expect(days).toHaveCount(7)
  await expect(days.last()).toHaveText('3.2MMon Nov 30 · $41')
  await expect(page.getByText('About $197 in the last 7 days')).toBeVisible()
})

test('load failures show an inline error with Try again', async ({ page }) => {
  await demo(page, { fail: 'runs' })
  await page.goto('/admin')
  await expect(page.getByRole('alert').filter({ hasText: "Couldn't load recent runs. Try again." })).toBeVisible({ timeout: 5000 })
  await expect(page.getByRole('region', { name: 'Held for review' })).toBeVisible()
})

test('roles: an admin stays on admin pages; a student cannot open them', async ({ page }) => {
  await demo(page)
  await page.goto('/plan')
  await expect(page).toHaveURL(/\/admin$/)
})

test('a student who opens /admin goes Home', async ({ page }) => {
  await page.goto('/admin/held')
  await expect(page).toHaveURL(/\/$/)
})

test('demo sign-in as admin opens the console; Sign out returns to sign in', async ({ page }) => {
  await page.addInitScript(() => sessionStorage.setItem('runway.demo', JSON.stringify({ signedOut: true })))
  await page.goto('/login')
  await page.getByLabel('Email').fill('admin@example.com')
  await page.getByLabel('Password').fill('demo-password-1')
  await page.getByRole('button', { name: 'Sign in' }).click()
  await expect(page).toHaveURL(/\/admin$/)
  await page.getByRole('button', { name: 'Sign out' }).click()
  await expect(page).toHaveURL(/\/login$/)
})

test('admin pages render without console errors', async ({ page }) => {
  const errors: string[] = []
  page.on('console', (m) => m.type() === 'error' && errors.push(m.text()))
  page.on('pageerror', (e) => errors.push(String(e)))
  await demo(page)
  for (const p of ['/admin', '/admin/held', '/admin/usage', '/admin/evals']) {
    await page.goto(p)
    await expect(page.getByRole('navigation', { name: 'Admin' })).toBeVisible()
    await page.waitForTimeout(400)
  }
  expect(errors).toEqual([])
})
