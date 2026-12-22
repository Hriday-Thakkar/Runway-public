import { expect, test } from '@playwright/test'

test('question resolves in place, bell count drops, change answer reopens', async ({ page }) => {
  await page.goto('/')
  await expect(page.getByRole('link', { name: 'Notifications, 2 need you' })).toBeVisible()
  await page.getByRole('button', { name: 'Yes, it moved' }).click()
  await expect(page.getByRole('status').first()).toContainText('You said yes. Quiz 8 moved to Thu Dec 10.')
  await expect(page.getByRole('link', { name: 'Notifications, 1 need you' })).toBeVisible()
  await expect(page.getByText('ECON 101 question waiting')).toHaveCount(0)
  await page.getByRole('button', { name: 'Change answer' }).click()
  await expect(page.getByRole('button', { name: 'Yes, it moved' })).toBeVisible()
})

test('undo plan, redo, then revert the date through the confirm modal', async ({ page }) => {
  await page.goto('/')
  await page.getByRole('button', { name: 'Undo plan, keep new date' }).click()
  await expect(page.getByRole('button', { name: 'Redo plan' })).toBeVisible()
  await expect(page.getByText('Plan undone.')).toBeVisible()
  await page.getByRole('button', { name: 'Redo plan' }).click()
  await page.getByRole('button', { name: 'Revert the date too…' }).click()
  await expect(page.getByRole('dialog', { name: 'Keep the old date?' })).toBeVisible()
  await page.getByRole('button', { name: 'Yes, keep Dec 9' }).click()
  await expect(page.getByRole('button', { name: /Redo \(use Dec 11 again\)/ })).toBeVisible()
})

test('week bar tooltip shows on keyboard focus', async ({ page }) => {
  await page.goto('/')
  await page.getByRole('button', { name: /^Thu, 4.5 hours planned/ }).focus()
  await page.keyboard.press('Tab')
  await expect(page.getByRole('button', { name: /^Fri, 6 hours planned/ })).toBeFocused()
  await expect(page.getByText('Essay 3 final pass · 10:00').first()).toBeVisible()
})
