import { expect, test } from '@playwright/test'

// 06 Study Buddy, narrow build (Dec 9): correct an item Runway read from Canvas. On the demo layer the
// reading is a word match; the real model and its checks are tested in backend/tests/api/test_buddy.py.

const box = (page: import('@playwright/test').Page) => page.getByLabel('Message Study Buddy')

test('a placeholder is proposed, applied with Apply, and undone, all by keyboard', async ({ page }) => {
  await page.goto('/study-buddy')
  await box(page).fill('My STAT 301 Midterm 2 is just a placeholder')
  await box(page).press('Enter')
  const log = page.getByRole('log', { name: 'Conversation' })
  await expect(log.getByText('STAT 301 Midterm 2 is only a placeholder?')).toBeVisible()
  await expect(log.getByText('Nothing changes until you press Apply.', { exact: false })).toBeVisible()
  await log.getByRole('button', { name: 'Apply' }).focus()
  await page.keyboard.press('Enter')
  await expect(log.getByText('Midterm 2 cancelled.', { exact: false })).toBeVisible()
  // Once applied, the "press Apply" question is gone: only Done and Undo are left.
  await expect(log.getByText('Nothing changes until you press Apply.', { exact: false })).toHaveCount(0)
  await log.getByRole('button', { name: 'Undo' }).click()
  await expect(log.getByText('Undone. The item and your plan are back as they were.')).toBeVisible()
})

test('Cancel changes nothing; an ambiguous name asks which one', async ({ page }) => {
  await page.goto('/study-buddy')
  await box(page).fill('midterm 2 was cancelled')
  await page.getByRole('button', { name: 'Send' }).click()
  const log = page.getByRole('log', { name: 'Conversation' })
  await expect(log.getByText('More than one item could match. Which one do you mean?')).toBeVisible()
  const apply = log.getByRole('button', { name: 'Apply' })
  await expect(apply).toBeDisabled()
  await log.getByRole('button', { name: 'This one' }).first().click()
  await expect(apply).toBeEnabled()
  await log.getByRole('button', { name: 'Cancel' }).click()
  await expect(log.getByText('Okay, nothing changed.')).toBeVisible()
  await expect(apply).toHaveCount(0)
})

test('something that is not a correction gets the fixed reply and no Apply', async ({ page }) => {
  await page.goto('/study-buddy')
  await box(page).fill('what is on the final?')
  await box(page).press('Enter')
  const log = page.getByRole('log', { name: 'Conversation' })
  await expect(log.getByText('I can fix items Runway read from Canvas', { exact: false })).toBeVisible()
  await expect(log.getByRole('button', { name: 'Apply' })).toHaveCount(0)
})

test('"it\'s done" is proposed as done, never as cancelled, and Apply marks it done', async ({ page }) => {
  await page.goto('/study-buddy')
  const log = page.getByRole('log', { name: 'Conversation' })
  await box(page).fill('my STAT 301 Midterm 2 is done, I finished it')
  await box(page).press('Enter')
  await expect(log.getByText('is done? Then I’ll mark it done', { exact: false })).toBeVisible()
  await expect(log.getByText('cancelled?', { exact: false })).toHaveCount(0)
  await log.getByRole('button', { name: 'Apply' }).click()
  await expect(log.getByText('marked done', { exact: false })).toBeVisible()
})

test('removing study blocks: asked, applied with Apply, and undone', async ({ page }) => {
  await page.goto('/study-buddy')
  const log = page.getByRole('log', { name: 'Conversation' })
  await box(page).fill('remove monday study blocks for STAT')
  await box(page).press('Enter')
  await expect(log.getByText('Take out 1 STAT study block?', { exact: false })).toBeVisible()
  await expect(log.getByText('Nothing changes until you press Apply.', { exact: false })).toBeVisible()
  await log.getByRole('button', { name: 'Apply' }).click()
  await expect(log.getByText('Removed 1 STAT study block.', { exact: false })).toBeVisible()
  await expect(log.getByText('Nothing changes until you press Apply.', { exact: false })).toHaveCount(0)
  await log.getByRole('button', { name: 'Undo' }).click()
  await expect(log.getByText('Undone. Your study blocks are back as they were.')).toBeVisible()
})

test('adding study time shows the exact time first, and asks for a length when it is missing', async ({ page }) => {
  await page.goto('/study-buddy')
  const log = page.getByRole('log', { name: 'Conversation' })
  await box(page).fill('add a study block for ECON')
  await box(page).press('Enter')
  await expect(log.getByText('How long should the study block be?', { exact: false })).toBeVisible()
  await box(page).fill('add 2 hours of study for ECON')
  await box(page).press('Enter')
  await expect(log.getByText('Add 2 h of study for ECON 101 Quiz 8 on Wed, 4:00 pm?', { exact: false })).toBeVisible()
  await log.getByRole('button', { name: 'Apply' }).last().click()
  await expect(log.getByText('Added 2 h of ECON study.', { exact: false })).toBeVisible()
})

test('a starter chip fills the composer and keeps focus there; Send is off while it is empty', async ({ page }) => {
  await page.goto('/study-buddy')
  await expect(page.getByRole('button', { name: 'Send' })).toBeDisabled()
  await page.getByRole('button', { name: 'Only a placeholder' }).click()
  await expect(box(page)).toHaveValue('Only a placeholder: ')
  await expect(box(page)).toBeFocused()
})
