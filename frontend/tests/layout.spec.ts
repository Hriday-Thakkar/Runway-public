import { expect, test, type Page } from '@playwright/test'

// QA1 report, UI pass and H7: text stays inside study blocks, all seven days fit, nothing jumps when a
// status line or error appears, the toast stays off the content, narrow prep bars fit, and 390 px works.

const grid = (page: Page) => page.getByRole('region', { name: /^Week grid/ })

test('every study block keeps its text inside the card', async ({ page }) => {
  await page.goto('/plan')
  await expect(grid(page).locator('.blk')).toHaveCount(18)
  const spill = await page.$$eval('.blk', (els) =>
    els.filter((b) => {
      const box = b.getBoundingClientRect()
      return Array.from(b.children).some((c) => (c as HTMLElement).offsetParent !== null && c.getBoundingClientRect().bottom > box.bottom + 0.5)
    }).map((b) => b.getAttribute('aria-label')),
  )
  expect(spill).toEqual([])
})

test('Past changes start closed, so all seven days fit at 1440 px', async ({ page }) => {
  await page.goto('/plan')
  await expect(page.getByRole('button', { name: 'Past changes', exact: true })).toHaveAttribute('aria-expanded', 'false')
  await expect(page.getByRole('complementary', { name: 'Past changes' })).toHaveCount(0)
  const [scroll, client] = await grid(page).evaluate((e) => [e.scrollWidth, e.clientWidth])
  expect(scroll).toBeLessThanOrEqual(client)
  await expect(page.locator('#day-Sun')).toBeInViewport()
})

test('skipping a block shows the quiet note without moving the grid', async ({ page }) => {
  await page.goto('/plan')
  const before = (await grid(page).boundingBox())!.y
  await page.locator('.blk').first().click()
  await page.getByRole('dialog').getByRole('button', { name: 'Skip and re-plan' }).click()
  await expect(page.getByRole('status').filter({ hasText: /^Skipped Monday's ENGL block/ })).toBeVisible()
  expect((await grid(page).boundingBox())!.y).toBe(before)
})

test('Create code stays put while the email error shows and while typing', async ({ page }) => {
  await page.goto('/settings')
  const create = page.getByRole('button', { name: 'Create code' })
  await page.getByLabel('Their email (optional)').fill('x')
  await create.click()
  const error = page.getByText('Enter an email address like name@example.com.')
  await expect(error).toBeVisible()
  const withError = (await create.boundingBox())!.y
  await page.getByLabel('Their email (optional)').fill('tester@exam')
  await expect(error).toBeVisible()
  expect((await create.boundingBox())!.y).toBe(withError)
  await page.getByLabel('Their email (optional)').fill('tester@example.com')
  await create.click()
  await expect(error).toHaveCount(0)
})

test('the Settings toast sits in the left column, off the cards', async ({ page, context }) => {
  await context.grantPermissions(['clipboard-read', 'clipboard-write'])
  await page.goto('/settings')
  await page.getByRole('button', { name: 'Create code' }).click()
  await page.getByRole('button', { name: 'Copy code' }).click()
  const toast = page.locator('.toast-host .tooltip')
  await expect(toast).toHaveText('Code copied')
  const t = (await toast.boundingBox())!
  const card = (await page.getByRole('region', { name: 'Share with a supporter' }).boundingBox())!
  expect(t.x + t.width).toBeLessThanOrEqual(card.x)
})

test('a one-day prep bar fits its text and still names the assessment', async ({ page }) => {
  await page.goto('/plan/glance')
  const bar = page.getByRole('link', { name: /^Since Fri prep, COMP SCI 400 Project P5, / })
  await expect(bar).toHaveText(/since Fri\s*prep/)
  expect(await bar.evaluate((e) => Array.from(e.children).some((c) => c.scrollWidth > c.clientWidth))).toBe(false)
})

test.describe('at 390 px', () => {
  test.use({ viewport: { width: 390, height: 844 } })

  for (const path of ['/', '/plan', '/plan/glance', '/classes', '/classes/stat', '/notifications', '/settings', '/settings/privacy']) {
    test(`${path}: nothing scrolls sideways; the nav is a bottom tab bar`, async ({ page }) => {
      await page.goto(path)
      await expect(page.getByRole('heading', { level: 1 }).first()).toBeVisible()
      await page.waitForTimeout(300)
      expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390)
      const nav = page.getByRole('navigation', { name: 'Main' })
      const box = (await nav.boundingBox())!
      expect(box.y + box.height).toBeGreaterThan(844 - 20)
      for (const name of ['Home', 'Plan', 'Classes']) await expect(nav.getByRole('link', { name, exact: true })).toBeInViewport()
      await expect(nav.getByRole('link', { name: /^Notifications/ })).toBeInViewport()
    })
  }

  test('Past changes stack under the grid at full width', async ({ page }) => {
    await page.goto('/plan')
    await page.getByRole('button', { name: 'Past changes', exact: true }).click()
    const aside = (await page.getByRole('complementary', { name: 'Past changes' }).boundingBox())!
    const g = (await grid(page).boundingBox())!
    expect(aside.y).toBeGreaterThan(g.y + g.height - 1)
    expect(aside.x + aside.width).toBeLessThanOrEqual(390)
  })
})
