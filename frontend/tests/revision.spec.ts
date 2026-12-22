import { expect, test, type Page } from '@playwright/test'
import AxeBuilder from '@axe-core/playwright'
import { audit } from './a11y-audit.ts'

// Class page revision set (DESIGN §3.57, INTERACTIONS 03). The demo layer returns a fixed STAT set.

async function demo(page: Page, flags: Record<string, unknown>) {
  await page.addInitScript((f) => sessionStorage.setItem('runway.demo', JSON.stringify(f)), flags)
}

const card = (page: Page) => page.getByRole('region', { name: /Revision set|Practice for/ })

test('makes a set for the next exam and shows where each answer came from', async ({ page }) => {
  await page.goto('/classes/stat')
  await expect(card(page).getByText('Practice questions for your next STAT 301 exam or quiz', { exact: false })).toBeVisible()
  await card(page).getByRole('button', { name: 'Make a revision set' }).click()
  await expect(page.getByRole('heading', { name: 'Practice for Midterm 2' })).toBeVisible()
  await expect(card(page).getByText('Fri Dec 11 · 2 of 2 questions checked against your STAT 301 files.')).toBeVisible()
  await expect(card(page).getByRole('listitem')).toHaveCount(2)
  await expect(card(page).getByRole('button', { name: 'Make a new set' })).toBeVisible()
})

test('a right answer says Right and quotes the file', async ({ page }) => {
  await page.goto('/classes/stat')
  await card(page).getByRole('button', { name: 'Make a revision set' }).click()
  const q1 = card(page).getByRole('group', { name: /standard error/ })
  await q1.getByRole('button', { name: 'It shrinks' }).click()
  await expect(q1.getByRole('button', { name: 'It shrinks' })).toHaveAttribute('aria-pressed', 'true')
  const result = card(page).getByRole('listitem').first().getByRole('status')
  await expect(result.getByText('Right', { exact: true })).toBeVisible()
  await expect(result.getByText('“The standard error shrinks as the sample size grows.”', { exact: false })).toBeVisible()
  await expect(result.getByText('Week 12 notes.pdf')).toBeVisible()
})

test('a wrong answer says Not quite and can be tried again', async ({ page }) => {
  await page.goto('/classes/stat')
  await card(page).getByRole('button', { name: 'Make a revision set' }).click()
  const item = card(page).getByRole('listitem').first()
  await item.getByRole('button', { name: 'It grows' }).click()
  await expect(item.getByText('Not quite', { exact: true })).toBeVisible()
  await expect(item.getByRole('button', { name: 'It shrinks' })).toBeDisabled()
  await item.getByRole('button', { name: 'Try again' }).click()
  await expect(item.getByRole('button', { name: 'It shrinks' })).toBeEnabled()
})

test('a class with no files says so, and an AI failure says to try again', async ({ page }) => {
  await page.goto('/classes/econ')
  await card(page).getByRole('button', { name: 'Make a revision set' }).click()
  await expect(card(page).getByRole('alert')).toHaveText("Runway hasn't read any course files for this class yet, so there's nothing to make questions from.")

  await demo(page, { fail: 'revision' })
  await page.goto('/classes/stat')
  await card(page).getByRole('button', { name: 'Make a revision set' }).click()
  await expect(card(page).getByRole('alert')).toHaveText("Runway couldn't reach the AI just now. Try again shortly.")
})

test('the button says Making questions while it works', async ({ page }) => {
  await demo(page, { delayMs: 600 })
  await page.goto('/classes/stat')
  await card(page).getByRole('button', { name: 'Make a revision set' }).click()
  await expect(card(page).getByRole('button', { name: 'Making questions…' })).toBeDisabled()
  await expect(page.getByRole('heading', { name: 'Practice for Midterm 2' })).toBeVisible()
})

test('the answered set has no axe or audit findings', async ({ page }) => {
  await page.goto('/classes/stat')
  await card(page).getByRole('button', { name: 'Make a revision set' }).click()
  await card(page).getByRole('listitem').first().getByRole('button', { name: 'It grows' }).click()
  await card(page).getByRole('listitem').nth(1).getByRole('button', { name: 'A range of plausible values for a parameter' }).click()
  const tags = ['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa', 'wcag22aa', 'best-practice']
  const r = await new AxeBuilder({ page }).withTags(tags).analyze()
  expect(r.violations.flatMap((v) => v.nodes.map((n) => `${v.id}: ${n.target.join(' ')}`))).toEqual([])
  expect(await page.evaluate(audit)).toEqual([])
})
