import { expect, test, type Page } from '@playwright/test'

// Canvas files setting (DESIGN §3.62, INTERACTIONS 07 and 01): one choice for every class, on the
// Connect page and in Settings → Connections. The demo keeps it in memory.

async function demo(page: Page, flags: Record<string, unknown>) {
  await page.addInitScript((f) => sessionStorage.setItem('runway.demo', JSON.stringify(f)), flags)
}

const card = (page: Page) => page.getByRole('region', { name: 'Canvas files' })

test('starts on syllabus only; choosing course files shows the size choice and saves', async ({ page }) => {
  await page.goto('/settings/connections')
  const files = page.getByRole('radiogroup', { name: 'Files Runway may read' })
  await expect(files.getByRole('radio', { name: 'Only the syllabus' })).toHaveAttribute('aria-checked', 'true')
  await expect(card(page).getByText('It never opens your other course files.', { exact: false })).toBeVisible()
  await expect(card(page).getByRole('radiogroup', { name: 'Largest file it may download' })).toHaveCount(0)

  await files.getByRole('radio', { name: 'Syllabus and course files' }).click()
  await expect(files.getByRole('radio', { name: 'Syllabus and course files' })).toHaveAttribute('aria-checked', 'true')
  await expect(card(page).getByText('It keeps only the text, never the file.', { exact: false })).toBeVisible()
  await expect(card(page).getByTestId('files-status')).toHaveText('Saved until you reload.')

  const size = card(page).getByRole('radiogroup', { name: 'Largest file it may download' })
  await expect(size.getByRole('radio', { name: '10 MB' })).toHaveAttribute('aria-checked', 'true')
  await size.getByRole('radio', { name: '5 MB' }).click()
  await expect(size.getByRole('radio', { name: '5 MB' })).toHaveAttribute('aria-checked', 'true')

  await files.getByRole('radio', { name: 'Only the syllabus' }).click()
  await expect(card(page).getByRole('radiogroup', { name: 'Largest file it may download' })).toHaveCount(0)
})

test('a failed save says so and keeps the old choice', async ({ page }) => {
  await demo(page, { fail: 'files' })
  await page.goto('/settings/connections')
  await card(page).getByRole('radio', { name: 'Syllabus and course files' }).click()
  await expect(card(page).getByTestId('files-status')).toHaveText("Couldn't save. Your setting didn't change. Try again.")
  await expect(card(page).getByRole('radio', { name: 'Only the syllabus' })).toHaveAttribute('aria-checked', 'true')
})

test('the choice is part of setup on the Connect page', async ({ page }) => {
  await page.goto('/connect')
  await expect(card(page)).toBeVisible()
  await expect(card(page).getByText('you can change it in Settings', { exact: false })).toBeVisible()
})

test('a class with no files points to the setting from the revision set', async ({ page }) => {
  await page.goto('/classes/econ')
  const rev = page.getByRole('region', { name: /Revision set/ })
  await rev.getByRole('button', { name: 'Make a revision set' }).click()
  await rev.getByRole('link', { name: 'Change in Settings' }).click()
  await expect(page).toHaveURL(/\/settings\/connections$/)
  await expect(card(page)).toBeVisible()
})
