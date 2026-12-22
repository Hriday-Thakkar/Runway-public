import { expect, test, type Page } from '@playwright/test'

/** Demo-only switches read by src/data/plan.ts (never used by the real API). */
async function demo(page: Page, flags: Record<string, unknown>) {
  await page.addInitScript((f) => sessionStorage.setItem('runway.demo', JSON.stringify(f)), flags)
}

const grid = (page: Page) => page.getByRole('region', { name: /^Week grid/ })
const monBlock = (page: Page) => page.getByRole('button', { name: /^ENGL · Essay 3 argument, (Done · )?10–12( · \d of \d)?, Mon Nov 30/ })
const history = (page: Page) => page.getByRole('complementary', { name: 'Past changes' })
/** Past changes start closed; open them. */
const openHistory = (page: Page) => page.getByRole('button', { name: 'Past changes', exact: true }).click()

test('header, grid and history read the plan data', async ({ page }) => {
  await page.goto('/plan')
  await expect(page.getByRole('heading', { level: 1, name: 'This week' })).toBeVisible()
  await expect(page.getByText('Plan v15 · updated today 9:12 am')).toBeVisible()
  await expect(page.getByText('31.5 h of study, Nov 30 – Dec 6. Normal week.')).toBeVisible()
  await expect(grid(page)).toHaveAccessibleName(/18 study blocks, 4 calendar events, 2 deadlines/)
  await expect(grid(page).locator('button.blk')).toHaveCount(18)
  await expect(grid(page).locator('[data-day] .event')).toHaveCount(4)
  await expect(grid(page).getByText('ECON Quiz 8')).toBeVisible()
  await expect(history(page)).toHaveCount(0)
  await openHistory(page)
  await expect(history(page).getByText('Current plan')).toBeVisible()
  await expect(history(page).getByRole('button', { name: /^Restore v1[234]$/ })).toHaveCount(3)
  await expect(page.getByText(/overdue|you missed/i)).toHaveCount(0)
})

test('a 10–12 block sits at 10 am and spans two hours', async ({ page }) => {
  await page.goto('/plan')
  const col = await page.locator('[data-day="Mon"]').boundingBox()
  const blk = await monBlock(page).boundingBox()
  expect(col && blk).toBeTruthy()
  expect(Math.round(blk!.y - col!.y)).toBe(82)
  expect(Math.round(blk!.height)).toBe(76)
})

test('block tooltip says why on hover and on focus; Esc hides it', async ({ page }) => {
  await page.goto('/plan')
  await monBlock(page).hover()
  await expect(page.getByRole('tooltip')).toContainText('Why:')
  await page.mouse.move(0, 0)
  await monBlock(page).focus()
  await expect(page.getByRole('tooltip')).toContainText('Why:')
  await page.keyboard.press('Escape')
  await expect(page.getByRole('tooltip')).toHaveCount(0)
})

test('Basic mode: tooltip uses the plain line', async ({ page }) => {
  await demo(page, { basicWhy: true })
  await page.goto('/plan')
  await monBlock(page).focus()
  await expect(page.getByRole('tooltip')).toContainText('Why:')
  await expect(page.getByRole('tooltip')).not.toContainText('Saturday')
})

test('not-everything-fits banner and the free time dialog', async ({ page }) => {
  await page.goto('/plan')
  const banner = page.getByRole('region', { name: 'Not everything fits this week' })
  await expect(banner).toContainText('Cut: 1 h of optional ECON reading')
  const trigger = banner.getByRole('button', { name: 'See free time' })
  await trigger.click()
  const dialog = page.getByRole('dialog', { name: 'Free time this week' })
  await expect(dialog.getByRole('list', { name: 'Free slots' }).getByRole('listitem').first()).toBeVisible()
  await page.keyboard.press('Escape')
  await expect(dialog).toHaveCount(0)
  await expect(trigger).toBeFocused()
})

test('no banner when everything fits', async ({ page }) => {
  await demo(page, { allFits: true })
  await page.goto('/plan')
  await expect(page.getByRole('heading', { name: 'This week' })).toBeVisible()
  await expect(page.getByText('Not everything fits this week')).toHaveCount(0)
})

test('Term view shows the busyness chart with a breakdown', async ({ page }) => {
  await page.goto('/plan')
  const term = page.getByRole('button', { name: 'Term', exact: true })
  await term.click()
  await expect(term).toHaveAttribute('aria-pressed', 'true')
  const chart = page.getByRole('group', { name: /^Busyness by week/ })
  for (const n of ['46', '22', '59', '65', '100']) await expect(chart).toHaveAccessibleName(new RegExp(`\\b${n}\\b`))
  await expect(chart).toHaveAccessibleName(/Crunch/)
  await expect(chart.locator('button[aria-pressed="true"]')).toHaveAccessibleName(/Crunch/)
  await expect(page.getByRole('status').filter({ hasText: 'Numbers checked against Canvas and your calendar' })).toBeVisible()
  await expect(page.getByText('Not everything fits this week')).toHaveCount(0)
  await page.getByRole('button', { name: 'Week', exact: true }).click()
  await expect(grid(page)).toBeVisible()
})

test('Past changes start closed, toggle, and restore a version after a confirm', async ({ page }) => {
  await page.goto('/plan')
  const toggle = page.getByRole('button', { name: 'Past changes', exact: true })
  await expect(toggle).toHaveAttribute('aria-expanded', 'false')
  await expect(history(page)).toHaveCount(0)
  await toggle.click()
  await expect(toggle).toHaveAttribute('aria-expanded', 'true')
  await history(page).getByRole('button', { name: 'Close past changes' }).click()
  await expect(history(page)).toHaveCount(0)
  await toggle.click()

  await history(page).getByRole('button', { name: 'Restore v14' }).click()
  let dialog = page.getByRole('dialog', { name: 'Restore v14?' })
  await expect(dialog).toContainText('v15 stays in your history')
  await dialog.getByRole('button', { name: 'Cancel' }).click()
  await expect(history(page).getByRole('button', { name: 'Restore v14' })).toBeVisible()

  await history(page).getByRole('button', { name: 'Restore v14' }).click()
  dialog = page.getByRole('dialog', { name: 'Restore v14?' })
  await dialog.getByRole('button', { name: 'Restore v14' }).click()
  await expect(dialog).toHaveCount(0)
  await expect(history(page).getByRole('button', { name: 'Restore v15' })).toBeVisible()
  await expect(history(page).getByRole('button', { name: 'Restore v14' })).toHaveCount(0)
})

test('restore failure shows the inline error and keeps the plan', async ({ page }) => {
  await demo(page, { fail: 'restore' })
  await page.goto('/plan')
  await openHistory(page)
  await history(page).getByRole('button', { name: 'Restore v13' }).click()
  const dialog = page.getByRole('dialog', { name: 'Restore v13?' })
  await dialog.getByRole('button', { name: 'Restore v13' }).click()
  await expect(dialog.getByRole('alert')).toHaveText("Couldn't restore the plan. Your plan didn't change. Try again.")
})

test('block drawer: what to study, Mark done, then Mark not done', async ({ page }) => {
  await page.goto('/plan')
  await monBlock(page).click()
  const drawer = page.getByRole('dialog', { name: 'ENGL · Essay 3 argument' })
  await expect(drawer.getByRole('heading', { name: 'What to study' })).toBeVisible()
  await expect(drawer.getByRole('heading', { name: "Why it's here" })).toBeVisible()
  await drawer.getByRole('button', { name: 'Mark done' }).click()
  await expect(drawer.getByRole('button', { name: 'Marking…' })).toHaveAttribute('aria-busy', 'true')
  await expect(drawer.getByRole('button', { name: 'Mark not done' })).toBeVisible()
  await page.keyboard.press('Escape')
  await expect(page.getByRole('button', { name: /Essay 3 argument, Done · 10–12( · \d of \d)?, .*\. Open block/ })).toContainText('Done · 10–12')
  await expect(monBlock(page)).toBeFocused()
})

test('Mark done failure shows the inline error', async ({ page }) => {
  await demo(page, { fail: 'done' })
  await page.goto('/plan')
  await monBlock(page).click()
  const drawer = page.getByRole('dialog', { name: 'ENGL · Essay 3 argument' })
  await drawer.getByRole('button', { name: 'Mark done' }).click()
  await expect(drawer.getByRole('alert')).toHaveText("Couldn't mark the block. Your plan didn't change. Try again.")
})

test('Skip and re-plan removes the block with a quiet note and a new version', async ({ page }) => {
  await page.goto('/plan')
  await monBlock(page).click()
  await page.getByRole('dialog').getByRole('button', { name: 'Skip and re-plan' }).click()
  await expect(page.getByRole('dialog')).toHaveCount(0)
  await expect(page.getByRole('status').filter({ hasText: "Skipped Monday's ENGL block. Its 2 h aren't planned anywhere yet." })).toBeVisible()
  await expect(monBlock(page)).toHaveCount(0)
  await expect(grid(page).locator('button.blk')).toHaveCount(17)
  await openHistory(page)
  await expect(history(page).getByText('v16', { exact: true })).toBeVisible()
})

test('keyboard: Tab reaches a block, Enter opens it, Esc closes it', async ({ page }) => {
  await page.goto('/plan')
  await page.getByRole('button', { name: 'See free time' }).focus()
  for (let i = 0; i < 40; i++) {
    await page.keyboard.press('Tab')
    if (await monBlock(page).evaluate((el) => el === document.activeElement)) break
  }
  await expect(monBlock(page)).toBeFocused()
  await page.keyboard.press('Enter')
  await expect(page.getByRole('dialog', { name: 'ENGL · Essay 3 argument' })).toBeVisible()
  await page.keyboard.press('Escape')
  await expect(page.getByRole('dialog')).toHaveCount(0)
})

test('?day=Fri puts focus on Friday', async ({ page }) => {
  await page.goto('/plan?day=Fri')
  await expect(page.locator('#day-Fri')).toBeFocused()
})

test('empty plan shows the reading line', async ({ page }) => {
  await demo(page, { emptyPlan: true })
  await page.goto('/plan')
  await expect(page.getByText('Runway is reading your classes. Your plan will appear here.')).toBeVisible()
})

test('loading shows a grid skeleton', async ({ page }) => {
  await demo(page, { delayMs: 1500 })
  await page.goto('/plan')
  await expect(page.getByRole('status', { name: 'Loading your plan' })).toBeVisible()
  await expect(grid(page)).toBeVisible({ timeout: 5000 })
})

test('week arrows move Day by day between weeks; This week comes back', async ({ page }) => {
  await page.goto('/plan')
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('This week')
  await page.getByRole('button', { name: 'Next week' }).click()
  await expect(page).toHaveURL(/\/plan\?week=2026-12-07/)
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('Week of Dec 7')
  await expect(page.getByText('Nothing is planned for this week.')).toBeVisible()
  await page.getByRole('button', { name: 'Previous week' }).click()
  await page.getByRole('button', { name: 'Previous week' }).click()
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('Week of Nov 23')
  await page.getByRole('button', { name: 'This week', exact: true }).click()
  await expect(page).toHaveURL(/\/plan$/)
  await expect(monBlock(page)).toBeVisible()
})

test('Pick a time moves a block to a free time the student chooses', async ({ page }) => {
  await page.goto('/plan')
  await monBlock(page).click()
  const drawer = page.getByRole('dialog', { name: 'ENGL · Essay 3 argument' })
  const toggle = drawer.getByRole('button', { name: 'Pick a time' })
  await toggle.click()
  await expect(toggle).toHaveAttribute('aria-expanded', 'true')
  await expect(drawer.getByText('Free times this week that fit 2 h and end before it\'s due.')).toBeVisible()
  // Essay 3 is due Fri Dec 4 at 11:59 pm, so nothing after that day is offered.
  await expect(drawer.getByRole('group', { name: 'Fri Dec 4' })).toBeVisible()
  await expect(drawer.getByRole('group', { name: 'Sat Dec 5' })).toHaveCount(0)
  await drawer.getByRole('button', { name: 'Move to Wed Dec 2 at 10:30 am' }).click()
  await expect(page.getByRole('dialog')).toHaveCount(0)
  await expect(page.getByRole('status').filter({ hasText: "Moved Monday's ENGL block to Wednesday at 10:30 am." })).toBeVisible()
  await expect(page.getByRole('button', { name: /^ENGL · Essay 3 argument, 10:30–12:30( · \d of \d)?, Wed Dec 2/ })).toBeVisible()
})

test('Pick a time: a failed move keeps the block and says so', async ({ page }) => {
  await demo(page, { fail: 'move' })
  await page.goto('/plan')
  await monBlock(page).click()
  const drawer = page.getByRole('dialog', { name: 'ENGL · Essay 3 argument' })
  await drawer.getByRole('button', { name: 'Pick a time' }).click()
  await drawer.getByRole('button', { name: 'Move to Wed Dec 2 at 10:30 am' }).click()
  await expect(drawer.getByRole('alert')).toHaveText("Couldn't move the block. Your plan didn't change. Try again.")
})
