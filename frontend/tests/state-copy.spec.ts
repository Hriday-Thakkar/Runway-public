import { expect, test, type Page } from '@playwright/test'

// QA1 part 3: guards and copy that say what the demo really does (LOCAL_ONLY in src/data/mode.ts).

const monBlock = (page: Page) => page.getByRole('button', { name: /^ENGL · Essay 3 argument, (Done · )?10–12( · \d of \d)?, Mon Nov 30/ })
const laterBlock = (page: Page) => page.getByRole('button', { name: /, Tue Dec 1/ }).first()
const drawer = (page: Page) => page.getByRole('dialog')

test('the nav says the demo resets on reload', async ({ page }) => {
  await page.goto('/')
  await expect(page.getByRole('navigation', { name: 'Main' }).getByText('Demo · resets on reload')).toBeVisible()
})

test('a block on a later day cannot be marked done yet', async ({ page }) => {
  await page.goto('/plan')
  await laterBlock(page).click()
  const mark = drawer(page).getByRole('button', { name: 'Mark done' })
  await expect(mark).toBeDisabled()
  await expect(drawer(page).getByText('You can mark it done on Tue Dec 1.')).toBeVisible()
  await expect(mark).toHaveAccessibleDescription('You can mark it done on Tue Dec 1.')
})

test('a done block has no Skip; marking it not done brings Skip back', async ({ page }) => {
  await page.goto('/plan')
  await monBlock(page).click()
  await drawer(page).getByRole('button', { name: 'Mark done' }).click()
  await expect(drawer(page).getByRole('button', { name: 'Mark not done' })).toBeVisible()
  await expect(drawer(page).getByRole('button', { name: 'Skip and re-plan' })).toHaveCount(0)
  await expect(drawer(page).getByText('Done blocks stay in your plan. Mark it not done to skip it.')).toBeVisible()
  await drawer(page).getByRole('button', { name: 'Mark not done' }).click()
  await expect(drawer(page).getByRole('button', { name: 'Skip and re-plan' })).toBeVisible()
})

test('a restore replaces the skip note', async ({ page }) => {
  await page.goto('/plan')
  await monBlock(page).click()
  await drawer(page).getByRole('button', { name: 'Skip and re-plan' }).click()
  await expect(page.getByText("Skipped Monday's ENGL block.", { exact: false })).toBeVisible()
  await page.getByRole('button', { name: 'Past changes', exact: true }).click()
  await page.getByRole('complementary', { name: 'Past changes' }).getByRole('button', { name: 'Restore v15' }).click()
  await page.getByRole('dialog', { name: 'Restore v15?' }).getByRole('button', { name: 'Restore v15' }).click()
  await expect(page.getByText("Now on v15. This demo keeps only the current blocks, so the grid doesn't change.")).toBeVisible()
  // The history row for v16 keeps its reason; the quiet note above the grid is what changes.
  await expect(page.getByRole('status').filter({ hasText: "Skipped Monday's ENGL block." })).toHaveCount(0)
})

test('the red dot goes once a question is answered', async ({ page }) => {
  await page.goto('/notifications')
  const card = page.getByRole('article').filter({ hasText: "I'm 48% sure" })
  await expect(card.locator('.dot')).toHaveCount(1)
  await card.getByRole('button', { name: 'Yes, it moved' }).click()
  const answered = page.getByRole('article').filter({ hasText: 'You said yes.' })
  await expect(answered.locator('.dot')).toHaveCount(0)
})

test('a new code shows as a pending row until they join', async ({ page }) => {
  await page.goto('/settings')
  const invite = page.getByRole('region', { name: 'Share with a supporter' })
  await invite.getByLabel('Their email (optional)').fill('tester@example.com')
  await invite.getByRole('button', { name: 'Create code' }).click()
  await expect(page.getByText('tester@example.com · Parent', { exact: false })).toBeVisible()
  await expect(page.getByText(/Code made Today 9:24 am · works until Mon Dec 7 · will see .* after they join/)).toBeVisible()
})

test('Download my data says where the file went', async ({ page }) => {
  await page.goto('/settings/privacy')
  const stores = page.getByRole('region', { name: 'What Runway stores' })
  await Promise.all([page.waitForEvent('download'), stores.getByRole('button', { name: 'Download my data' }).click()])
  await expect(page.getByRole('status').filter({ hasText: 'Saved runway-my-data.json to your downloads.' })).toBeVisible()
})

test('Sharing says Settings opens there and what it holds', async ({ page }) => {
  await page.goto('/settings')
  await expect(page.getByText('Settings opens here: who can see your summary, and what Runway stores about you.')).toBeVisible()
  await page.goto('/settings/autonomy')
  await expect(page.getByText('Settings opens here', { exact: false })).toHaveCount(0)
})

test('At a glance says why it opened on next week; picking a week hides the line', async ({ page }) => {
  await page.goto('/plan/glance')
  await expect(page.getByText('Opens on your next busy week. Select This week to go back to now.')).toBeVisible()
  await page.getByRole('button', { name: 'Next week' }).click()
  await expect(page.getByText('Opens on your next busy week', { exact: false })).toHaveCount(0)
})

test('the class page shows one block’s own hours', async ({ page }) => {
  await page.goto('/classes/econ')
  await expect(page.getByText(/· 1\.5 h focus block/).first()).toBeVisible()
  await expect(page.getByText('· 3 h focus block')).toHaveCount(0)
})
