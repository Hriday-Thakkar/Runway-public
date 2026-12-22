import { expect, test, type Page } from '@playwright/test'

/** Demo-only switches read by src/data/glance.ts (never used by the real API). */
async function demo(page: Page, flags: Record<string, unknown>) {
  await page.addInitScript((f) => sessionStorage.setItem('runway.demo', JSON.stringify(f)), flags)
}

const lanes = (page: Page) => page.getByRole('list', { name: 'Prep windows' }).getByRole('listitem')
const lane = (page: Page, name: string) => lanes(page).filter({ hasText: name })
const overlap = (page: Page) => page.getByRole('list', { name: 'Overlap' }).getByRole('listitem')
const chip = (page: Page, key: string) => page.getByRole('button', { name: new RegExp(`^${key} · .* confidence`) })

test('opens on next week with the headline, lanes, calendar and overlap from the data', async ({ page }) => {
  await page.goto('/plan/glance')
  await expect(page.getByText('Week at a glance · Dec 7 – Dec 13')).toBeVisible()
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('Heavy week: 6 things overlap on Thu')
  await expect(page.getByText('Two midterms and a project land Tue–Fri, and finals prep starts underneath them.', { exact: false })).toBeVisible()
  await expect(page.getByRole('navigation', { name: 'Main' }).getByRole('link', { name: 'Plan' })).toHaveAttribute('aria-current', 'page')
  await expect(page.getByRole('navigation', { name: 'Plan layout' }).getByRole('link', { name: 'At a glance' })).toHaveAttribute('aria-current', 'page')
  await expect(page.getByRole('group', { name: 'Week, Dec 7 – Dec 13' })).toBeVisible()
  await expect(page.getByRole('button', { name: 'This week', exact: true })).toBeVisible()

  await expect(lanes(page)).toHaveCount(7)
  await expect(lanes(page).first()).toContainText('COMP SCI 400 Project P5')
  await expect(lane(page, 'COMP SCI 400 Project P5')).toContainText('On track · starts 4 days ahead, Fri Dec 4')
  await expect(lane(page, 'COMP SCI 400 Project P5')).toContainText('← since Fri')
  await expect(lane(page, 'MATH 340 Final')).toContainText('due Tue Dec 15 →')
  await expect(page.locator('[data-due-tile]')).toHaveCount(3)
  await expect(lane(page, 'STAT 301 Midterm 2').locator('[data-due-tile]')).toContainText('STAT midterm')
  await expect(lane(page, 'STAT 301 Midterm 2').locator('[data-due-tile]')).toContainText('11 am')

  await expect(page.getByRole('list', { name: 'Calendar events' }).getByRole('listitem')).toHaveText([/Shift 5–9 pm/, /Shift 5–9 pm/])
  await expect(overlap(page)).toHaveText(
    ['Busy', 'Busy', 'Busy', 'Overlap', 'Overlap', 'Busy', 'Busy'].map((w, i) => new RegExp(`${w}${[3, 3, 4, 6, 5, 4, 4][i]} at once`)),
  )
  await expect(page.getByText(/overdue|you missed/i)).toHaveCount(0)
})

test('week arrows step through any week, keep it in the address, and This week comes back', async ({ page }) => {
  await page.goto('/plan/glance')
  await page.getByRole('button', { name: 'Next week' }).click()
  await expect(page).toHaveURL(/week=2026-12-14/)
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('Crunch week: 4 things overlap on Mon')
  await expect(page.getByText('Three finals and a portfolio land Tue–Fri.', { exact: false })).toBeVisible()
  await expect(page.locator('[data-due-tile]')).toHaveCount(4)

  await page.getByRole('button', { name: 'Previous week' }).click()
  await page.getByRole('button', { name: 'Previous week' }).click()
  await expect(page).toHaveURL(/week=2026-11-30/)
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('Normal week: prep is spread out')
  await expect(page.getByRole('list', { name: 'Calendar events' }).getByRole('listitem')).toHaveCount(4)
  await expect(page.locator('[data-overlap="Overlap"]')).toHaveCount(0)
  await expect(page.getByRole('group', { name: /^Week, / })).toContainText('This week')

  // More than one week back works too (the old picker started at this week).
  await page.getByRole('button', { name: 'Previous week' }).click()
  await expect(page).toHaveURL(/week=2026-11-23/)
  await page.reload()
  await expect(page.getByRole('group', { name: 'Week, Nov 23 – Nov 29' })).toBeVisible()
  await page.getByRole('button', { name: 'This week', exact: true }).click()
  await expect(page).toHaveURL(/week=2026-11-30/)

  // Switching to Day by day keeps the week.
  await page.getByRole('button', { name: 'Next week' }).click()
  await page.getByRole('navigation', { name: 'Plan layout' }).getByRole('link', { name: 'Day by day' }).click()
  await expect(page).toHaveURL(/\/plan\?week=2026-12-07/)
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('Week of Dec 7')
})

test('a chip previews another level: bars move, Reset restores the real view', async ({ page }) => {
  await page.goto('/plan/glance')
  const bar = page.getByRole('link', { name: /^(Since \w+, )?STAT 301 Midterm 2 prep/ })
  const before = await bar.boundingBox()

  await chip(page, 'STAT').click()
  await expect(chip(page, 'STAT')).toHaveAccessibleName('STAT · Strong confidence (yours is On track). Select to change.')
  await expect(lane(page, 'STAT 301 Midterm 2')).toContainText('Strong · starts 3 days ahead, Tue Dec 8')
  await expect(page.getByRole('status').filter({ hasText: 'Preview only: STAT as Strong. Your real plan doesn\'t change.' })).toBeVisible()
  await expect(overlap(page).first()).toContainText('Calm2 at once')
  await expect.poll(async () => (await bar.boundingBox())!.x).toBeGreaterThan(before!.x + 50)

  await page.getByRole('button', { name: 'Reset' }).click()
  await expect(chip(page, 'STAT')).toHaveAccessibleName('STAT · On track confidence. Select to change.')
  await expect(lane(page, 'STAT 301 Midterm 2')).toContainText('On track · starts 5 days ahead, Sun Dec 6')
  await expect(page.getByRole('button', { name: 'Reset' })).toHaveCount(0)
})

test('chips cycle through the three levels and back', async ({ page }) => {
  await page.goto('/plan/glance')
  await chip(page, 'ENGL').click()
  await expect(chip(page, 'ENGL')).toContainText('ENGL · On track')
  await chip(page, 'ENGL').click()
  await expect(chip(page, 'ENGL')).toContainText('ENGL · Strong')
  await expect(lane(page, 'ENGL 201 Portfolio')).toContainText('Strong · starts 5 days ahead, Sun Dec 13')
  await chip(page, 'ENGL').click()
  await expect(chip(page, 'ENGL')).toContainText('ENGL · Needs attention')
  await expect(page.getByRole('button', { name: 'Reset' })).toHaveCount(0)
})

test('a prep bar opens Day by day with that assessment in focus', async ({ page }) => {
  await page.goto('/plan/glance')
  await page.getByRole('link', { name: /^(Since \w+, )?STAT 301 Midterm 2 prep/ }).click()
  await expect(page).toHaveURL(/\/plan\?item=STAT/)
  await expect(page.getByRole('status').filter({ hasText: /Showing \d+ study blocks? for STAT 301 Midterm 2\. Others are faded\./ })).toBeVisible()
  await expect(page.getByRole('navigation', { name: 'Plan layout' }).getByRole('link', { name: 'Day by day' })).toHaveAttribute('aria-current', 'page')
  await page.getByRole('link', { name: 'Show all blocks' }).click()
  await expect(page).toHaveURL(/\/plan$/)
  await expect(page.getByText(/Others are faded/)).toHaveCount(0)
})

test('a prep bar with no blocks this week says so', async ({ page }) => {
  await page.goto('/plan/glance')
  await page.getByRole('link', { name: /^MATH 340 Final prep/ }).click()
  await expect(page.getByRole('status').filter({ hasText: 'No study blocks for MATH 340 Final this week.' })).toBeVisible()
})

test('keyboard: Tab reaches a prep bar and Enter follows it', async ({ page }) => {
  await page.goto('/plan/glance')
  await chip(page, 'ECON').focus()
  const first = page.getByRole('link', { name: /COMP SCI 400 Project P5/ })
  for (let i = 0; i < 10; i++) {
    await page.keyboard.press('Tab')
    if (await first.evaluate((el) => el === document.activeElement)) break
  }
  await expect(first).toBeFocused()
  await page.keyboard.press('Enter')
  await expect(page).toHaveURL(/item=COMP/)
})

test('Day by day links to At a glance', async ({ page }) => {
  await page.goto('/plan')
  await page.getByRole('navigation', { name: 'Plan layout' }).getByRole('link', { name: 'At a glance' }).click()
  await expect(page).toHaveURL(/\/plan\/glance$/)
  await expect(page.getByRole('heading', { level: 1 })).toHaveText(/week:/)
})

test('load failure shows the inline error with Try again', async ({ page }) => {
  await demo(page, { fail: 'glance' })
  await page.goto('/plan/glance')
  await expect(page.getByRole('alert')).toHaveText("Couldn't load the week at a glance. Try again.", { timeout: 5000 })
  await expect(page.getByRole('button', { name: 'Try again' })).toBeVisible()
})

test('preview failure keeps the real view and says the plan did not change', async ({ page }) => {
  await demo(page, { fail: 'preview' })
  await page.goto('/plan/glance')
  await chip(page, 'STAT').click()
  await expect(page.getByRole('status').filter({ hasText: "Couldn't show that preview. Your plan didn't change. Try again." })).toBeVisible()
  await expect(lane(page, 'STAT 301 Midterm 2')).toContainText('On track · starts 5 days ahead')
})

test('empty week shows the plain line', async ({ page }) => {
  await demo(page, { emptyGlance: true })
  await page.goto('/plan/glance')
  await expect(page.getByText('Nothing to prepare this week. Prep windows show up here as deadlines come near.')).toBeVisible()
})

test('loading shows a lane skeleton', async ({ page }) => {
  await demo(page, { delayMs: 1500 })
  await page.goto('/plan/glance')
  await expect(page.getByRole('status', { name: 'Loading the week at a glance' })).toBeVisible()
  await expect(lanes(page)).toHaveCount(7, { timeout: 5000 })
})
