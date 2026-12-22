import { expect, test } from '@playwright/test'

// QA1 report items C4, M7, L10 and H4: no tab without a screen, a real not-found page, a readable crumb
// for an unknown class, and a Start button that opens its block.

test('the nav has a Study Buddy tab that opens its screen (un-cut Dec 9, narrow build)', async ({ page }) => {
  await page.goto('/')
  const nav = page.getByRole('navigation', { name: 'Main' })
  await nav.getByRole('link', { name: 'Study Buddy' }).click()
  await expect(page).toHaveURL(/\/study-buddy$/)
  await expect(page.getByRole('heading', { level: 1, name: 'Study Buddy' })).toBeVisible()
  await expect(page).toHaveTitle('Study Buddy · Runway')
})

test('an unknown URL shows a not-found page with its own title and a way Home', async ({ page }) => {
  await page.goto('/this-page-does-not-exist')
  await expect(page.getByRole('heading', { level: 1, name: "We couldn't find that page" })).toBeVisible()
  await expect(page).toHaveTitle('Page not found · Runway')
  await expect(page.getByText('Good morning, Maya')).toHaveCount(0)
  await expect(page.getByRole('navigation', { name: 'Main' }).locator('[aria-current="page"]')).toHaveCount(0)
  await page.getByRole('link', { name: 'Go to Home' }).click()
  await expect(page).toHaveURL(/\/$/)
  await expect(page.getByRole('heading', { level: 1, name: 'Good morning, Maya' })).toBeVisible()
})

test('an unknown class: the breadcrumb says "Class not found", not the raw slug', async ({ page }) => {
  await page.goto('/classes/nonexistent')
  await expect(page.getByRole('heading', { level: 1, name: "We couldn't find that class" })).toBeVisible()
  const crumb = page.getByRole('navigation', { name: 'Breadcrumb' })
  await expect(crumb.locator('[aria-current="page"]')).toHaveText('Class not found')
  await expect(crumb).not.toContainText('NONEXISTENT')
  await expect(page).toHaveTitle('Class not found · Runway')
})

test("Home's Start button opens that study block on Plan; closing it does not reopen it", async ({ page }) => {
  await page.goto('/')
  await page.getByRole('link', { name: 'Start 10:00 study block' }).click()
  await expect(page).toHaveURL(/\/plan$/)
  const drawer = page.getByRole('dialog', { name: 'ENGL · Essay 3 argument' })
  await expect(drawer.getByRole('heading', { name: 'What to study' })).toBeVisible()
  await page.keyboard.press('Escape')
  await expect(drawer).toHaveCount(0)
  await page.reload()
  await expect(page.getByRole('region', { name: /^Week grid/ })).toBeVisible()
  await expect(page.getByRole('dialog')).toHaveCount(0)
})

test('Start skips a block that is already done and moves to the next one today', async ({ page }) => {
  await page.goto('/plan')
  await page.locator('.blk').first().click()
  await page.getByRole('dialog').getByRole('button', { name: 'Mark done' }).click()
  await expect(page.getByRole('dialog').getByRole('button', { name: 'Mark not done' })).toBeVisible()
  await page.keyboard.press('Escape')
  await page.getByRole('navigation', { name: 'Main' }).getByRole('link', { name: 'Home' }).click()
  await expect(page.getByRole('link', { name: /^Start \d+:\d\d study block$/ })).not.toHaveText('Start 10:00 study block')
})

test('the Plan legend and Privacy table no longer name Google Calendar', async ({ page }) => {
  await page.goto('/plan')
  await expect(page.getByText('Your calendar events')).toBeVisible()
  await expect(page.getByText(/Google Calendar/)).toHaveCount(0)
  await page.goto('/settings/privacy')
  await expect(page.getByRole('rowheader', { name: 'Canvas calendar' })).toBeVisible()
  await expect(page.getByRole('main').getByText(/Google Calendar|Study Buddy/)).toHaveCount(0)
})
