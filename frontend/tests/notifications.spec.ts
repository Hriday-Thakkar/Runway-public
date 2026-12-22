import { expect, test, type Page } from '@playwright/test'

/** Demo-only switches read by src/data/notifications.ts (never used by the real API). */
async function demo(page: Page, flags: Record<string, unknown>) {
  await page.addInitScript((f) => sessionStorage.setItem('runway.demo', JSON.stringify(f)), flags)
}

const changeCard = (page: Page) => page.getByRole('article', { name: /Midterm 2 moved/ })
const questionCard = (page: Page) => page.getByRole('article', { name: /Is ECON 101 Quiz 8 moving/ })

test('tabs show counts from the data; Needs you is the default', async ({ page }) => {
  await page.goto('/notifications')
  await expect(page.getByRole('heading', { level: 1, name: 'Notifications' })).toBeVisible()
  const needs = page.getByRole('tab', { name: /Needs you/ })
  await expect(needs).toHaveAttribute('aria-selected', 'true')
  await expect(needs).toHaveText(/Needs you\s*2/)
  await expect(page.getByRole('tab', { name: /Updates/ })).toHaveText(/Updates\s*3/)
  await expect(page.getByText('Missed blocks never pile up here.')).toBeVisible()
})

test('applied change card shows the quote, what changed and its three actions', async ({ page }) => {
  await page.goto('/notifications')
  const card = changeCard(page)
  await expect(card.getByRole('heading', { name: 'Midterm 2 moved: Wed Dec 9 → Fri Dec 11' })).toBeVisible()
  await expect(card.getByText('Today, 9:12 am')).toBeVisible()
  await expect(card.getByText('Midterm 2 is moving from Wednesday Dec 9 to Friday, December 11, same time (11:00 am).')).toBeVisible()
  await expect(card.getByText('Prof. Dana Lee · STAT 301 · Canvas announcement')).toBeVisible()
  await expect(card.getByText('2 Stats blocks moved later. CS Project P5 starts 1 day earlier.')).toBeVisible()
  for (const name of ['Undo plan', 'Undo date too…', 'See full announcement']) {
    await expect(card.getByRole('button', { name })).toBeVisible()
  }
})

test('undo plan locks the button, shows the undone state, and redo restores it', async ({ page }) => {
  await page.goto('/notifications')
  const card = changeCard(page)
  await card.getByRole('button', { name: 'Undo plan' }).click()
  const busy = card.getByRole('button', { name: 'Undoing…' })
  await expect(busy).toHaveAttribute('aria-busy', 'true')
  await expect(card.getByText('Plan undone. Midterm 2 stays on Fri Dec 11, but your prep may not cover the last days before it.')).toBeVisible()
  await expect(card.getByText('2 Stats blocks moved later.', { exact: false })).toHaveCSS('text-decoration-line', 'line-through')
  await card.getByRole('button', { name: 'Redo plan' }).click()
  await expect(card.getByRole('button', { name: 'Undo plan' })).toBeVisible()
  await expect(card.getByText('Plan undone.', { exact: false })).toHaveCount(0)
})

test('a double press on Undo plan runs once', async ({ page }) => {
  await page.goto('/notifications')
  const btn = changeCard(page).getByRole('button', { name: 'Undo plan' })
  await btn.dblclick()
  await expect(changeCard(page).getByRole('button', { name: 'Redo plan' })).toBeVisible()
  // A second run would have flipped it back to applied; it stays undone.
  await page.waitForTimeout(500)
  await expect(changeCard(page).getByRole('button', { name: 'Redo plan' })).toBeVisible()
})

test('undo date too: confirm modal, cancel, Esc returns focus, then revert', async ({ page }) => {
  await page.goto('/notifications')
  const card = changeCard(page)
  const trigger = card.getByRole('button', { name: 'Undo date too…' })
  await trigger.click()
  const dialog = page.getByRole('dialog', { name: 'Keep the old date?' })
  await expect(dialog).toBeVisible()
  await dialog.getByRole('button', { name: 'Keep Dec 11' }).click()
  await expect(dialog).toBeHidden()
  await expect(card.getByRole('button', { name: 'Undo plan' })).toBeVisible()

  await trigger.click()
  await expect(dialog).toBeVisible()
  await page.keyboard.press('Escape')
  await expect(dialog).toBeHidden()
  await expect(trigger).toBeFocused()

  await trigger.click()
  await dialog.getByRole('button', { name: 'Yes, keep Dec 9' }).click()
  await expect(card.getByRole('button', { name: 'Redo (use Dec 11 again)' })).toBeVisible()
  await expect(card.getByText("You kept Wed Dec 9 for Midterm 2. This demo doesn't change your plan yet.")).toBeVisible()
  await expect(card.getByRole('button', { name: 'Undo plan' })).toHaveCount(0)
})

test('unsure card: yes resolves in place, bell drops by one, change answer reopens', async ({ page }) => {
  await page.goto('/notifications')
  const card = questionCard(page)
  await expect(card.getByText("I'm 48% sure this moves Quiz 8.")).toBeVisible()
  await expect(card.getByText('Your plan still prepares for Thu Dec 3.', { exact: false })).toBeVisible()
  await expect(page.getByRole('link', { name: 'Notifications, 2 need you' })).toBeVisible()
  await card.getByRole('button', { name: 'Yes, it moved' }).click()
  await expect(card.getByRole('status')).toHaveText("You said yes. Quiz 8 moved to Thu Dec 10. This demo doesn't change your plan yet.")
  await expect(page.getByRole('link', { name: 'Notifications, 1 need you' })).toBeVisible()
  await card.getByRole('button', { name: 'Change answer' }).click()
  await expect(card.getByRole('button', { name: 'Yes, it moved' })).toBeVisible()
  await expect(page.getByRole('link', { name: 'Notifications, 2 need you' })).toBeVisible()
})

test('state is shared with Home in both directions', async ({ page }) => {
  await page.goto('/')
  await page.getByRole('button', { name: 'Undo plan, keep new date' }).click()
  await expect(page.getByRole('button', { name: 'Redo plan' })).toBeVisible()
  await page.getByRole('link', { name: /^Notifications/ }).click()
  await expect(changeCard(page).getByRole('button', { name: 'Redo plan' })).toBeVisible()
  await changeCard(page).getByRole('button', { name: 'Redo plan' }).click()
  await questionCard(page).getByRole('button', { name: 'No' }).click()
  await page.getByRole('link', { name: 'Home' }).click()
  await expect(page.getByRole('button', { name: 'Undo plan, keep new date' })).toBeVisible()
  await expect(page.getByText("You said no. Quiz 8 stays Thu Dec 3 and your plan didn't change.")).toBeVisible()
})

test('resolved items move to Updates after leaving the page', async ({ page }) => {
  await page.goto('/notifications')
  await questionCard(page).getByRole('button', { name: 'Yes, it moved' }).click()
  await expect(questionCard(page).getByRole('status')).toBeVisible()
  await page.getByRole('link', { name: 'Home' }).click()
  await page.getByRole('link', { name: /^Notifications/ }).click()
  await expect(questionCard(page)).toHaveCount(0)
  await expect(page.getByRole('tab', { name: /Updates/ })).toHaveText(/Updates\s*4/)
  await page.getByRole('tab', { name: /Updates/ }).click()
  await expect(page.getByRole('heading', { name: 'Is ECON 101 Quiz 8 moving to Thu Dec 10?' })).toBeVisible()
})

test('updates tab lists rows; see full announcement opens the source drawer', async ({ page }) => {
  await page.goto('/notifications')
  await changeCard(page).getByRole('button', { name: 'See full announcement' }).click()
  const drawer = page.getByRole('dialog', { name: 'Midterm 2 moved: Wed Dec 9 → Fri Dec 11' })
  await expect(drawer).toBeVisible()
  await page.keyboard.press('Escape')
  await expect(drawer).toBeHidden()

  await page.getByRole('tab', { name: /Updates/ }).click()
  const list = page.getByRole('region', { name: 'Updates' })
  await expect(list.getByRole('heading', { level: 3 })).toHaveText([
    'COMP SCI 400 announcement held for review',
    'Plan rebuilt for this week',
    'ENGL 201 Essay 3 rubric posted',
  ])
  await expect(list.getByRole('link', { name: 'Open plan' })).toBeVisible()
  await list.getByRole('button', { name: 'Undo' }).click()
  await expect(list.getByRole('button', { name: 'Redo' })).toBeVisible()
  await list.getByRole('button', { name: 'Read it' }).click()
  await expect(page.getByRole('dialog', { name: 'COMP SCI 400 announcement held for review' })).toBeVisible()
})

test('keyboard only: tabs with arrows, card buttons in order, Enter activates', async ({ page }) => {
  await page.goto('/notifications')
  const needs = page.getByRole('tab', { name: /Needs you/ })
  await needs.focus()
  await page.keyboard.press('ArrowRight')
  await expect(page.getByRole('tab', { name: /Updates/ })).toBeFocused()
  await expect(page.getByRole('tab', { name: /Updates/ })).toHaveAttribute('aria-selected', 'true')
  await page.keyboard.press('ArrowLeft')
  await expect(needs).toHaveAttribute('aria-selected', 'true')
  await page.keyboard.press('Tab')
  const card = changeCard(page)
  await expect(card.getByRole('button', { name: 'Undo plan' })).toBeFocused()
  await page.keyboard.press('Tab')
  await expect(card.getByRole('button', { name: 'Undo date too…' })).toBeFocused()
  await page.keyboard.press('Tab')
  await expect(card.getByRole('button', { name: 'See full announcement' })).toBeFocused()
  await page.keyboard.press('Tab')
  await expect(questionCard(page).getByRole('button', { name: 'Yes, it moved' })).toBeFocused()
  await page.keyboard.press('Enter')
  await expect(questionCard(page).getByRole('status')).toContainText('You said yes.')
})

test('a failed undo restores the button and shows the inline error', async ({ page }) => {
  await demo(page, { fail: 'undo' })
  await page.goto('/notifications')
  const card = changeCard(page)
  await card.getByRole('button', { name: 'Undo plan' }).click()
  await expect(card.getByRole('alert')).toHaveText("Couldn't undo the plan. Your plan didn't change. Try again.")
  await expect(card.getByRole('button', { name: 'Undo plan' })).toBeEnabled()
  await expect(card.getByRole('button', { name: 'Try again' })).toBeVisible()
  await expect(card.getByText('Plan undone.', { exact: false })).toHaveCount(0)
})

test('empty: both tabs say you are all caught up and the bell has no count', async ({ page }) => {
  await demo(page, { empty: true })
  await page.goto('/notifications')
  await expect(page.getByRole('tab', { name: /Updates/ })).toHaveAttribute('aria-selected', 'true')
  await expect(page.getByText("You're all caught up.")).toBeVisible()
  await page.getByRole('tab', { name: /Needs you/ }).click()
  await expect(page.getByText("You're all caught up.")).toBeVisible()
  await expect(page.getByRole('link', { name: 'Notifications', exact: true })).toBeVisible()
})

test('loading shows card-shaped skeletons', async ({ page }) => {
  await demo(page, { delayMs: 1500 })
  await page.goto('/notifications')
  await expect(page.getByRole('status', { name: 'Loading notifications' })).toBeVisible()
  await expect(page.locator('.skeleton').first()).toBeVisible()
  await expect(changeCard(page)).toBeVisible({ timeout: 5000 })
})

test('AI unavailable: Basic update badge and fallback line; numbers still show', async ({ page }) => {
  await demo(page, { basic: true })
  await page.goto('/notifications')
  const card = changeCard(page)
  await expect(card.getByText('Basic update')).toBeVisible()
  await expect(card.getByText("Explanation will appear when Runway's AI is back.")).toBeVisible()
  await expect(card.getByText('2 Stats blocks moved later.', { exact: false })).toBeVisible()
})
