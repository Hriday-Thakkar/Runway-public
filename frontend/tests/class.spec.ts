import { expect, test, type Page } from '@playwright/test'

/** Demo-only switches read by src/data/classes.ts (never used by the real API). */
async function demo(page: Page, flags: Record<string, unknown>) {
  await page.addInitScript((f) => sessionStorage.setItem('runway.demo', JSON.stringify(f)), flags)
}

const slider = (page: Page) => page.getByRole('slider')

test('hero reads the after-Quiz-3 numbers from the data', async ({ page }) => {
  await page.goto('/classes/stat')
  await expect(page.getByRole('heading', { level: 1, name: 'Intro to Statistical Methods' })).toBeVisible()
  await expect(page.getByRole('navigation', { name: 'Breadcrumb' })).toContainText('Classes/STAT 301')
  await expect(page.getByText('STAT 301 · Prof. Dana Lee')).toBeVisible()
  await expect(page.getByText('confidence 0.75, down from 0.82 after Quiz 3')).toBeVisible()
  await expect(page.getByText('You need 95.9% on the final for an AB, or 79.3% to keep your B.')).toBeVisible()
  await expect(page.getByRole('img', { name: 'Grade 83.1%, goal 88%' })).toBeVisible()
  await expect(page.getByText('Midterm 2 · Fri Dec 11, 11 am')).toBeVisible()
  await expect(page.getByRole('link', { name: 'Classes', exact: true }).first()).toHaveAttribute('aria-current', 'page')
})

test('Why panel: seven rows with direction words and sources; standing note', async ({ page }) => {
  await page.goto('/classes/stat')
  const why = page.getByRole('region', { name: 'Why Runway says “On track”' })
  await expect(why.getByRole('listitem')).toHaveCount(7)
  await expect(why.getByRole('listitem').first()).toContainText('Lowers: Quiz 3: 12.5/20 (62.5%), below your target')
  await expect(why.getByRole('listitem').nth(1)).toContainText('Helps:')
  await expect(why.getByRole('listitem').last()).toContainText('Neutral:')
  await expect(why.getByText('so your grade counts as 84.5% here instead of 83.1%')).toBeVisible()
})

test('a source link opens the drawer with the used part highlighted; Esc returns focus', async ({ page }) => {
  await page.goto('/classes/stat')
  const link = page.getByRole('button', { name: 'Canvas announcement · Prof. Lee: open the source' })
  await link.click()
  const drawer = page.getByRole('dialog', { name: 'Midterm 2 date change' })
  await expect(drawer).toContainText('Midterm 2 is moving from Wednesday Dec 9 to Friday, December 11')
  await expect(drawer.locator('mark')).toHaveText('from Wednesday Dec 9 to Friday, December 11')
  await expect(drawer).toContainText('Prof. Dana Lee · STAT 301 · Canvas announcement')
  await page.keyboard.press('Escape')
  await expect(drawer).toHaveCount(0)
  await expect(link).toBeFocused()
})

test('source failure shows the inline error with Try again', async ({ page }) => {
  await demo(page, { fail: 'source' })
  await page.goto('/classes/stat')
  await page.getByRole('button', { name: 'Canvas · Gradebook: open the source' }).click()
  await expect(page.getByRole('dialog').getByRole('alert')).toHaveText("Couldn't load the source. Try again.")
})

test('What to study and Coming up', async ({ page }) => {
  await page.goto('/classes/stat')
  const study = page.getByRole('region', { name: 'What to study' })
  await expect(study.getByRole('heading', { name: 'p-values and conclusions' })).toBeVisible()
  await expect(study.getByText('“You concluded ‘accept H0’ and misread the p-value in Q4.”')).toBeVisible()
  await expect(study.getByRole('link', { name: 'Mon Dec 7, 10 am · 1.5 h focus block' })).toHaveAttribute('href', '/plan')
  await expect(study.getByRole('heading', { name: 'Keep doing: setting up hypotheses' })).toBeVisible()
  const up = page.getByRole('region', { name: 'Coming up' })
  await expect(up.getByRole('listitem')).toHaveCount(2)
  await expect(up.getByRole('listitem').first()).toContainText('Fri Dec 11, 11 am')
  await expect(up.getByRole('listitem').last()).toContainText('From syllabus, page 3')
})

test('slider: live blend sentence, lowering saves on release without asking', async ({ page }) => {
  await page.goto('/classes/stat')
  const s = slider(page)
  await expect(s).toHaveValue('85')
  await expect(page.getByText('Runway thinks 0.75. You said 0.85. Planning uses 0.80.')).toBeVisible()
  await s.focus()
  await page.keyboard.press('ArrowLeft')
  await page.keyboard.press('ArrowLeft')
  await expect(page.getByText('Runway thinks 0.75. You said 0.83. Planning uses 0.79.')).toBeVisible()
  await expect(page.getByRole('status').filter({ hasText: 'Saved until you reload. Planning uses 0.79.' })).toBeVisible()
  await expect(page.getByRole('dialog')).toHaveCount(0)
  await expect(s).toHaveAttribute('aria-valuetext', '0.83, from 0 not sure to 1 very sure')
})

test('raising it asks first; Cancel puts it back', async ({ page }) => {
  await page.goto('/classes/stat')
  const s = slider(page)
  await s.focus()
  await page.keyboard.press('ArrowRight')
  const dialog = page.getByRole('dialog', { name: 'Use 0.81 for STAT 301?' })
  await expect(dialog).toContainText('Runway thinks 0.75. You said 0.86, which is higher.')
  await expect(dialog.getByRole('listitem').first()).toHaveText('Quiz 3: 12.5/20 (62.5%), below your target')
  await dialog.getByRole('button', { name: 'Cancel' }).click()
  await expect(dialog).toHaveCount(0)
  await expect(s).toHaveValue('85')
})

test('confirming the higher value saves the blend', async ({ page }) => {
  await page.goto('/classes/stat')
  await slider(page).focus()
  await page.keyboard.press('End')
  const dialog = page.getByRole('dialog', { name: 'Use 0.88 for STAT 301?' })
  await dialog.getByRole('button', { name: 'Use 0.88' }).click()
  await expect(page.getByRole('status').filter({ hasText: 'Saved until you reload. Planning uses 0.88.' })).toBeVisible()
})

test('confidence save failure shows the inline line', async ({ page }) => {
  await demo(page, { fail: 'confidence' })
  await page.goto('/classes/stat')
  await slider(page).focus()
  await page.keyboard.press('ArrowLeft')
  await expect(page.getByRole('status').filter({ hasText: "Couldn't save. Your plan didn't change. Try again." })).toBeVisible()
})

test('a class without an AI write-up shows only rows that follow from the data', async ({ page }) => {
  await page.goto('/classes/engl')
  await expect(page.getByRole('heading', { level: 1, name: 'Intermediate Composition' })).toBeVisible()
  await expect(page.getByText('Needs attention', { exact: true }).first()).toBeVisible()
  await expect(page.getByText(/You need .* on the final/)).toHaveCount(0)
  await expect(page.getByText('Grade is 82.1%, 5.9 points under your AB goal of 88%')).toBeVisible()
  await expect(page.getByText('Runway thinks 0.68. Move the slider to say how sure you feel.')).toBeVisible()
  await expect(page.getByRole('region', { name: 'What to study' }).getByRole('heading', { name: 'Essay 3 argument' })).toBeVisible()
})

test('unknown class: a calm not-found card', async ({ page }) => {
  await page.goto('/classes/xyz')
  await expect(page.getByRole('heading', { level: 1, name: "We couldn't find that class" })).toBeVisible()
  await page.getByRole('link', { name: 'See your classes' }).click()
  await expect(page.getByRole('heading', { level: 1, name: 'Classes' })).toBeVisible()
})

test('loading and error states', async ({ page }) => {
  await demo(page, { delayMs: 1500 })
  await page.goto('/classes/stat')
  await expect(page.getByRole('status', { name: 'Loading this class' })).toBeVisible()
  await expect(page.getByRole('heading', { level: 1, name: 'Intro to Statistical Methods' })).toBeVisible({ timeout: 5000 })
})

test('load failure: inline line and Try again', async ({ page }) => {
  await demo(page, { fail: 'class' })
  await page.goto('/classes/stat')
  await expect(page.getByRole('alert')).toHaveText("Couldn't load this class. Try again.")
  await expect(page.getByRole('button', { name: 'Try again' })).toBeVisible()
})

test('Home class card opens the class page; Classes list links back', async ({ page }) => {
  await page.goto('/')
  await page.getByRole('link', { name: /STAT 301/ }).first().click()
  await expect(page).toHaveURL(/\/classes\/stat$/)
  await page.getByRole('navigation', { name: 'Breadcrumb' }).getByRole('link', { name: 'Classes' }).click()
  await expect(page.getByRole('region', { name: 'Your classes' }).getByRole('link')).toHaveCount(5)
})

// G1: the goal card (DESIGN 3.57).
const goalGroup = (page: Page) => page.getByRole('group', { name: 'Goal for STAT 301' })

test('goal card: pick a letter with the mouse, save, and the hero and class card follow', async ({ page }) => {
  await page.goto('/classes/stat')
  await expect(page.getByRole('heading', { name: 'Your goal for STAT 301' })).toBeVisible()
  await expect(goalGroup(page).getByRole('button', { name: 'AB', exact: true })).toHaveAttribute('aria-pressed', 'true')
  const save = page.getByRole('button', { name: 'Save goal' })
  await expect(save).toBeDisabled() // the saved goal is already picked
  await goalGroup(page).getByRole('button', { name: 'C', exact: true }).click()
  await expect(page.getByText('C means 70% or higher in the class.')).toBeVisible()
  await expect(save).toBeEnabled()
  await save.click()
  await expect(page.getByRole('status').filter({ hasText: 'Saved' })).toHaveText('Saved until you reload. STAT 301 is now rated against your C goal.')
  await expect(page.getByText('Goal C (70%).')).toBeVisible()
  await expect(page.getByRole('img', { name: 'Grade 83.1%, goal 70%' })).toBeVisible()
  await expect(save).toBeDisabled()
  // A client-side move (a reload would reset the demo): the class list shows the new goal too.
  await page.getByRole('navigation', { name: 'Breadcrumb' }).getByRole('link', { name: 'Classes' }).click()
  await expect(page.getByRole('region', { name: 'Your classes' }).getByRole('link', { name: /STAT 301/ })).toContainText('Goal C · 70%')
})

test('goal card: keyboard only, and one primary button', async ({ page }) => {
  await page.goto('/classes/econ')
  const card = page.getByRole('region', { name: 'Your goal for ECON 101' })
  await expect(card.locator('.p-ink')).toHaveCount(1)
  await page.getByRole('group', { name: 'Goal for ECON 101' }).getByRole('button', { name: 'C', exact: true }).focus()
  await page.keyboard.press('Space')
  await page.keyboard.press('Tab')
  await expect(page.getByRole('button', { name: 'Save goal' })).toBeFocused()
  await page.keyboard.press('Enter')
  await expect(page.getByText('is now rated against your C goal.')).toBeVisible()
})

test('goal card: a failed save says nothing changed and can be retried', async ({ page }) => {
  await demo(page, { fail: 'goal' })
  await page.goto('/classes/stat')
  await goalGroup(page).getByRole('button', { name: 'A', exact: true }).click()
  await page.getByRole('button', { name: 'Save goal' }).click()
  await expect(page.getByText("Couldn't save your goal. Nothing changed. Try again.")).toBeVisible()
  await expect(page.getByRole('heading', { name: 'Your goal for STAT 301' })).toBeVisible() // the goal did not change
  await expect(page.getByRole('button', { name: 'Save goal' })).toBeEnabled()
})

test('From your syllabus: with nothing read yet the card offers a paste box and says what the demo does', async ({ page }) => {
  await page.goto('/classes/stat')
  const card = page.getByRole('region', { name: 'From your syllabus' })
  await expect(card).toContainText("Runway hasn't found a STAT 301 syllabus yet.")
  await card.getByRole('textbox', { name: 'Paste your STAT 301 syllabus' }).fill('Exams 60%.')
  await card.getByRole('button', { name: 'Read my syllabus' }).click()
  await expect(card.getByRole('status')).toContainText("This demo doesn't read syllabi yet.")
})
