import { expect, test, type Page } from '@playwright/test'

/** Demo-only switches read by src/data (never used by the real API). */
async function demo(page: Page, flags: Record<string, unknown>) {
  await page.addInitScript((f) => sessionStorage.setItem('runway.demo', JSON.stringify(f)), flags)
}

const join = (page: Page) => page.getByRole('region', { name: 'Enter a code from a student' })

test('a student makes a code; a parent enters it, creates an account and sees the student', async ({ page }) => {
  await page.goto('/settings')
  await page.getByRole('button', { name: 'Create code' }).click()
  const code = (await page.getByTestId('invite-code').textContent())!
  // The parent is on another device: nobody signed in there.
  await page.evaluate(() => sessionStorage.setItem('runway.demoAuth', JSON.stringify({ signedIn: false, user: null, taken: [] })))
  await page.goto('/join')
  await join(page).getByLabel('Code').fill(code.toLowerCase().replace('-', ' '))
  await join(page).getByLabel('Your name').fill('Pat Okafor')
  await join(page).getByLabel('Your email').fill('pat@example.com')
  await join(page).getByLabel('Password').fill('long enough')
  await join(page).getByRole('button', { name: 'Create account and join' }).click()
  await expect(page).toHaveURL(/\/supporter$/)
  await expect(page.getByRole('status').filter({ hasText: "You can now see Maya Okafor's summary." })).toBeVisible()
  await expect(page.getByRole('link', { name: 'Add a student with a code' })).toBeVisible()
})

test('the link fills in the code; empty fields say what is missing, first one focused', async ({ page }) => {
  await demo(page, { signedOut: true })
  await page.goto('/join/K7QM4-XPA9R')
  await expect(join(page).getByLabel('Code')).toHaveValue('K7QM4-XPA9R')
  await join(page).getByRole('button', { name: 'Create account and join' }).click()
  await expect(join(page).getByText('Enter your name.')).toBeVisible()
  await expect(join(page).getByText('Enter your email.')).toBeVisible()
  await expect(join(page).getByText('Use at least 8 characters.')).toBeVisible()
  await expect(join(page).getByLabel('Your name')).toBeFocused()
})

test('something that cannot be a code is caught before sending', async ({ page }) => {
  await demo(page, { signedOut: true })
  await page.goto('/join')
  await join(page).getByRole('button', { name: 'Create account and join' }).click()
  await expect(join(page).getByText('Enter the code the student gave you.')).toBeVisible()
  await join(page).getByLabel('Code').fill('ABC-123')
  await join(page).getByRole('button', { name: 'Create account and join' }).click()
  await expect(join(page).getByText('Enter the 10-character code, like K7QM4-XPA9R.')).toBeVisible()
  await expect(join(page).getByLabel('Code')).toBeFocused()
})

test('a code the server does not know says why it may not work', async ({ page }) => {
  await demo(page, { signedOut: true, fail: 'join-unknown' })
  await page.goto('/join/K7QM4-XPA9R')
  await join(page).getByLabel('Your name').fill('Pat Okafor')
  await join(page).getByLabel('Your email').fill('pat@example.com')
  await join(page).getByLabel('Password').fill('long enough')
  await join(page).getByRole('button', { name: 'Create account and join' }).click()
  await expect(join(page).getByText(/That code doesn't work\. .* Ask the student for a new one\./)).toBeVisible()
  await expect(join(page).getByLabel('Code')).toBeFocused()
  await expect(page).toHaveURL(/\/join\/K7QM4-XPA9R$/)
})

test('an email that already has an account points to Sign in first', async ({ page }) => {
  await demo(page, { signedOut: true, fail: 'join-taken' })
  await page.goto('/join/K7QM4-XPA9R')
  await join(page).getByLabel('Your name').fill('Pat Okafor')
  await join(page).getByLabel('Your email').fill('pat@example.com')
  await join(page).getByLabel('Password').fill('long enough')
  await join(page).getByRole('button', { name: 'Create account and join' }).click()
  await expect(join(page).getByText("That email can't be used. If you have an account, sign in first.")).toBeVisible()
  await expect(page.getByRole('link', { name: 'Sign in first' })).toBeVisible()
})

test('a signed-in supporter enters only the code', async ({ page }) => {
  await demo(page, { role: 'supporter' })
  await page.goto('/join')
  await expect(join(page).getByLabel('Your email')).toHaveCount(0)
  await join(page).getByLabel('Code').fill('K7QM4XPA9R')
  await join(page).getByRole('button', { name: 'Add student' }).click()
  await expect(page).toHaveURL(/\/supporter$/)
})

test('a signed-in student is asked to sign out first', async ({ page }) => {
  await page.goto('/join/K7QM4-XPA9R')
  await expect(page.getByRole('heading', { name: 'This page is for supporters' })).toBeVisible()
  await page.getByRole('button', { name: 'Sign out to use a code' }).click()
  await expect(join(page).getByLabel('Code')).toHaveValue('K7QM4-XPA9R')
})

test('Sign in links to the code page', async ({ page }) => {
  await demo(page, { signedOut: true })
  await page.goto('/login')
  await page.getByRole('link', { name: "Enter a student's code" }).click()
  await expect(page).toHaveURL(/\/join$/)
})
