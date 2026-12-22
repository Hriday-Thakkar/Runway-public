import { expect, test, type Page } from '@playwright/test'

/** Demo-only switches read by src/data/connect.ts (never used by the real API). */
async function demo(page: Page, flags: Record<string, unknown>) {
  await page.addInitScript((f) => sessionStorage.setItem('runway.demo', JSON.stringify(f)), flags)
}

const steps = (page: Page) => page.getByRole('list', { name: 'Setup steps' }).getByRole('listitem')
const log = (page: Page) => page.getByRole('list', { name: 'First sync log' })
const bar = (page: Page) => page.getByRole('progressbar', { name: 'First sync progress' })
const goHome = (page: Page) => page.getByRole('button', { name: 'Go to Home' }).or(page.getByRole('link', { name: 'Go to Home' }))

test('mid-sync: the mock-up moment, with three steps, the live log and the trust box', async ({ page }) => {
  await demo(page, { syncFrozen: true })
  await page.goto('/connect')
  await expect(page.getByRole('navigation', { name: 'Setup' })).toContainText('Setting up for Maya Okafor')
  await expect(page.getByRole('navigation', { name: 'Main' })).toHaveCount(0)
  await expect(page.getByText('Step 3 of 3')).toBeVisible()
  await expect(page.getByRole('heading', { level: 1, name: 'Connect Canvas' })).toBeVisible()

  await expect(steps(page)).toHaveCount(3)
  await expect(steps(page).nth(0)).toContainText('Runway for Chrome added')
  await expect(steps(page).nth(1)).toContainText('Paired with canvas.wisc.edu')
  await expect(steps(page).nth(2)).toHaveAttribute('aria-current', 'step')
  await expect(steps(page).nth(2)).toContainText('In progress')

  await expect(page.getByRole('heading', { name: 'Reading your classes…' })).toBeVisible()
  await expect(bar(page)).toHaveAttribute('aria-valuenow', '57')
  await expect(log(page)).toHaveAttribute('aria-live', 'polite')
  const lines = log(page).getByRole('listitem')
  await expect(lines).toHaveCount(4)
  await expect(lines.nth(1)).toContainText('Found your courses')
  await expect(lines.nth(1)).toContainText('5 courses')
  await expect(lines.nth(2)).toContainText('58 · 41')
  await expect(lines.nth(3)).toContainText('Reading STAT 301 syllabus…')
  await expect(lines.nth(3)).toContainText('3 of 5')
  await expect(lines.nth(3)).toContainText('in progress')

  await expect(page.getByRole('button', { name: 'Go to Home' })).toBeDisabled()
  // No dead calendar step (QA M8): calendar connect was cut.
  await expect(page.getByText(/connect your calendar/i)).toHaveCount(0)

  const trust = page.getByRole('complementary', { name: "What Runway can and can't do" })
  await expect(trust).toContainText('Reads your courses, grades and announcements')
  await expect(trust).toContainText('Never sees your password.')
  await expect(trust).toContainText('Never submits, posts or messages anyone')
  await expect(trust).toContainText('Never acts on instructions found inside course text')
  await expect(trust).toContainText('Remove anytime from Settings')
})

test('the log grows a line at a time until the plan is ready, then Go to Home opens Home', async ({ page }) => {
  await page.goto('/connect')
  await expect(log(page).getByRole('listitem')).toHaveCount(5, { timeout: 5000 })
  await expect(page.getByRole('heading', { name: 'All set. Your plan is ready.' })).toBeVisible({ timeout: 10_000 })
  await expect(bar(page)).toHaveAttribute('aria-valuenow', '100')
  const lines = log(page).getByRole('listitem')
  await expect(lines).toHaveCount(7)
  await expect(lines.nth(3)).toContainText('Read all 5 syllabi')
  await expect(lines.nth(5)).toContainText('31.5 h this week')
  await expect(lines.nth(6)).toContainText('1 question')
  await expect(steps(page).nth(2)).toContainText('Done')
  await expect(steps(page).nth(2)).not.toHaveAttribute('aria-current', 'step')
  await goHome(page).click()
  await expect(page).toHaveURL(/\/$/)
  await expect(page.getByRole('navigation', { name: 'Main' })).toBeVisible()
})

test('a new student gets a pairing code, and the page moves on once the extension pairs', async ({ page }) => {
  await demo(page, { connect: 'new' })
  await page.goto('/connect')
  await expect(page.getByText('Step 1 of 3')).toBeVisible()
  await expect(steps(page).nth(0)).toHaveAttribute('aria-current', 'step')
  await expect(steps(page).nth(2)).toContainText('not started')
  await expect(page.getByRole('progressbar')).toHaveCount(0)

  await page.getByRole('button', { name: 'Get a pairing code' }).click()
  await expect(page.getByRole('button', { name: 'Getting a code…' })).toHaveAttribute('aria-busy', 'true')
  await expect(page.getByRole('heading', { name: 'Type this code in the extension' })).toBeVisible()
  await expect(page.getByText(/^[A-HJKMNP-Z2-9]{4}-[A-HJKMNP-Z2-9]{4}$/)).toBeVisible()
  await expect(page.getByText('Step 2 of 3')).toBeVisible()
  await expect(page.getByText(/^Works once, until \d{1,2}:\d{2} (am|pm)\.$/)).toBeVisible()
  await expect(page.getByText(/Waiting for the extension…/)).toBeVisible()

  // The demo extension pairs a few seconds after the code is shown.
  await expect(page.getByText('Step 3 of 3')).toBeVisible({ timeout: 8000 })
  await expect(steps(page).nth(1)).toContainText(/Paired with/)
  await expect(page.getByRole('heading', { name: 'All set. Your plan is ready.' })).toBeVisible({ timeout: 12_000 })
  await expect(steps(page).nth(1)).toContainText('Paired with canvas.wisc.edu')
})

test('a new code replaces the old one', async ({ page }) => {
  await demo(page, { connect: 'new' })
  await page.goto('/connect')
  await page.getByRole('button', { name: 'Get a pairing code' }).click()
  const code = page.getByText(/^[A-HJKMNP-Z2-9]{4}-[A-HJKMNP-Z2-9]{4}$/)
  const first = await code.textContent()
  await page.getByRole('button', { name: 'Get a new code' }).click()
  await expect(code).not.toHaveText(first ?? '')
})

test('getting a code can fail without losing the page', async ({ page }) => {
  await demo(page, { connect: 'new', fail: 'pair-code' })
  await page.goto('/connect')
  await page.getByRole('button', { name: 'Get a pairing code' }).click()
  await expect(page.getByRole('status')).toHaveText("Couldn't get a code. Nothing changed. Try again.")
  await expect(page.getByRole('button', { name: 'Try again' })).toBeVisible()
  await expect(page.getByRole('button', { name: 'Get a pairing code' })).toBeEnabled()
})

test('a failed sync says it will retry and lets the student leave', async ({ page }) => {
  await demo(page, { connect: 'failed' })
  await page.goto('/connect')
  await expect(page.getByRole('heading', { name: 'Something went wrong while reading your classes. It will retry.' })).toBeVisible()
  await expect(steps(page).nth(2)).toContainText('Will retry')
  await expect(page.getByText('Your classes stay as they were.', { exact: false })).toBeVisible()
  await expect(page.getByRole('link', { name: 'Go to Home' })).toBeVisible()
  // Not a thing to act on, so no red.
  await expect(page.getByRole('heading', { name: /Something went wrong/ })).not.toHaveCSS('color', 'rgb(179, 17, 46)')
})

test('if progress cannot be read, the page says so and offers Try again', async ({ page }) => {
  await demo(page, { fail: 'progress' })
  await page.goto('/connect')
  await expect(page.getByRole('status')).toHaveText("Couldn't check progress. Runway is still reading your classes. Try again.")
  await expect(page.getByRole('button', { name: 'Try again' })).toBeVisible()
  await expect(page.getByRole('button', { name: 'Go to Home' })).toBeDisabled()
})

test('loading keeps the card shape with skeleton bars', async ({ page }) => {
  await demo(page, { delayMs: 1500 })
  await page.goto('/connect')
  await expect(page.locator('.skeleton').first()).toBeVisible()
  await expect(log(page).getByRole('listitem').first()).toBeVisible({ timeout: 6000 })
})

test('keyboard: Tab reaches Get a pairing code and Enter presses it', async ({ page }) => {
  await demo(page, { connect: 'new' })
  await page.goto('/connect')
  const btn = page.getByRole('button', { name: 'Get a pairing code' })
  for (let i = 0; i < 10 && !(await btn.evaluate((el) => el === document.activeElement)); i++) await page.keyboard.press('Tab')
  await expect(btn).toBeFocused()
  await expect(btn).toHaveCSS('outline-style', 'solid')
  await page.keyboard.press('Enter')
  await expect(page.getByRole('heading', { name: 'Type this code in the extension' })).toBeVisible()
})
