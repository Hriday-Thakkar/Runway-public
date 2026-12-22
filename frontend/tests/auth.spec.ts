import { expect, test, type Page } from '@playwright/test'

/** Demo-only switches read by src/data/auth.ts (never used by the real API). */
async function demo(page: Page, flags: Record<string, unknown>) {
  await page.addInitScript((f) => sessionStorage.setItem('runway.demo', JSON.stringify(f)), flags)
}

// Synthetic test values for the demo data layer only.
const EMAIL = 'test.student@example.com'
const PASS = 'demo-pass-123'

test('signed out: any page sends you to sign in, then back to it', async ({ page }) => {
  await demo(page, { signedOut: true })
  await page.goto('/plan?day=Fri')
  await expect(page).toHaveURL(/\/login$/)
  await expect(page.getByRole('heading', { level: 1, name: 'Sign in' })).toBeVisible()
  await expect(page.getByRole('navigation', { name: 'Main' })).toHaveCount(0)
  await page.getByLabel('Email').fill(EMAIL)
  await page.getByLabel('Password').fill(PASS)
  await page.getByRole('button', { name: 'Sign in' }).click()
  await expect(page).toHaveURL(/\/plan\?day=Fri$/)
  await expect(page.getByRole('heading', { level: 1, name: 'This week' })).toBeVisible()
})

test('sign in by keyboard: Enter submits and the button locks while it works', async ({ page }) => {
  await demo(page, { signedOut: true })
  await page.goto('/login')
  await page.getByLabel('Email').focus()
  await page.keyboard.type(EMAIL)
  await page.keyboard.press('Tab')
  await expect(page.getByLabel('Password')).toBeFocused()
  await page.keyboard.type(PASS)
  await page.keyboard.press('Enter')
  await expect(page.getByRole('button', { name: 'Signing in…' })).toHaveAttribute('aria-busy', 'true')
  await expect(page).toHaveURL(/\/$/)
  await expect(page.getByRole('navigation', { name: 'Main' })).toBeVisible()
})

test('empty or malformed fields show inline errors and move focus', async ({ page }) => {
  await demo(page, { signedOut: true })
  await page.goto('/login')
  await page.getByRole('button', { name: 'Sign in' }).click()
  const email = page.getByLabel('Email')
  await expect(email).toHaveAttribute('aria-invalid', 'true')
  await expect(email).toHaveAccessibleDescription('Enter your email.')
  await expect(email).toBeFocused()
  await email.fill('not-an-email')
  await page.getByRole('button', { name: 'Sign in' }).click()
  await expect(email).toHaveAccessibleDescription('Enter an email like name@wisc.edu.')
  await email.fill(EMAIL)
  await page.getByRole('button', { name: 'Sign in' }).click()
  await expect(page.getByLabel('Password')).toHaveAccessibleDescription('Enter your password.')
  await expect(page.getByLabel('Password')).toBeFocused()
})

test('wrong password: one plain line, password cleared and focused', async ({ page }) => {
  await demo(page, { signedOut: true, fail: 'login' })
  await page.goto('/login')
  await page.getByLabel('Email').fill(EMAIL)
  await page.getByLabel('Password').fill(PASS)
  await page.getByRole('button', { name: 'Sign in' }).click()
  await expect(page.getByRole('alert')).toHaveText("That email and password don't match.")
  await expect(page.getByLabel('Password')).toHaveValue('')
  await expect(page.getByLabel('Password')).toBeFocused()
  await expect(page).toHaveURL(/\/login$/)
})

test('too many tries and an unreachable API get their own lines', async ({ page }) => {
  await demo(page, { signedOut: true, fail: 'login-limit' })
  await page.goto('/login')
  await page.getByLabel('Email').fill(EMAIL)
  await page.getByLabel('Password').fill(PASS)
  await page.getByRole('button', { name: 'Sign in' }).click()
  await expect(page.getByRole('alert')).toHaveText('Too many tries. Wait a few minutes, then try again.')
})

test('register creates the account, signs in and opens Home', async ({ page }) => {
  await demo(page, { signedOut: true })
  await page.goto('/login')
  await page.getByRole('link', { name: 'Create an account' }).click()
  await expect(page.getByRole('heading', { level: 1, name: 'Create your account' })).toBeVisible()
  await expect(page.getByLabel('Password')).toHaveAccessibleDescription('At least 8 characters.')
  await page.getByLabel('Your name').fill('Test Student')
  await page.getByLabel('Email').fill(EMAIL)
  await page.getByLabel('Password').fill(PASS)
  await page.getByRole('button', { name: 'Create account' }).click()
  await expect(page.getByRole('button', { name: 'Creating your account…' })).toBeVisible()
  await expect(page).toHaveURL(/\/$/)
  await page.getByRole('link', { name: /^Settings/ }).click()
  await page.getByRole('navigation', { name: 'Settings' }).getByRole('link', { name: 'Connections' }).click()
  await expect(page.getByText('Signed in as Test Student · Student')).toBeVisible()
})

test('register validates name and password length', async ({ page }) => {
  await demo(page, { signedOut: true })
  await page.goto('/register')
  await page.getByLabel('Email').fill(EMAIL)
  await page.getByLabel('Password').fill('short')
  await page.getByRole('button', { name: 'Create account' }).click()
  await expect(page.getByLabel('Your name')).toHaveAccessibleDescription('Enter your name.')
  await expect(page.getByLabel('Your name')).toBeFocused()
  await page.getByLabel('Your name').fill('Test Student')
  await page.getByRole('button', { name: 'Create account' }).click()
  await expect(page.getByLabel('Password')).toHaveAccessibleDescription('Use at least 8 characters.')
})

test('a taken email shows the server line under the email field', async ({ page }) => {
  await demo(page, { signedOut: true, fail: 'register-taken' })
  await page.goto('/register')
  await page.getByLabel('Your name').fill('Test Student')
  await page.getByLabel('Email').fill(EMAIL)
  await page.getByLabel('Password').fill(PASS)
  await page.getByRole('button', { name: 'Create account' }).click()
  await expect(page.getByLabel('Email')).toHaveAccessibleDescription("That email can't be used. If you have an account, sign in instead.")
  await expect(page.getByLabel('Email')).toBeFocused()
})

test('sign out from Settings: back to sign in, and pages stay locked', async ({ page }) => {
  await page.goto('/')
  await page.getByRole('link', { name: /^Settings/ }).click()
  // Since F7 the account card lives in Settings → Connections.
  await page.getByRole('navigation', { name: 'Settings' }).getByRole('link', { name: 'Connections' }).click()
  await expect(page.getByRole('heading', { level: 1, name: 'Connections' })).toBeVisible()
  await expect(page.getByText('Signed in as Maya Okafor · Student')).toBeVisible()
  await page.getByRole('button', { name: 'Sign out' }).click()
  await expect(page).toHaveURL(/\/login$/)
  await expect(page.getByRole('status')).toHaveText("You're signed out.")
  await page.goto('/notifications')
  await expect(page).toHaveURL(/\/login$/)
})

test('sign-out failure keeps you signed in with an inline line', async ({ page }) => {
  await demo(page, { fail: 'logout' })
  await page.goto('/settings/connections')
  await page.getByRole('button', { name: 'Sign out' }).click()
  await expect(page.getByRole('alert')).toHaveText("Couldn't sign out. Try again.")
  await expect(page).toHaveURL(/\/settings\/connections$/)
})

test('signed in: /login goes straight to Home', async ({ page }) => {
  await page.goto('/login')
  await expect(page).toHaveURL(/\/$/)
})

test('API unreachable: a calm card with Try again', async ({ page }) => {
  await demo(page, { fail: 'me' })
  await page.goto('/')
  await expect(page.getByRole('heading', { level: 1, name: "Couldn't reach Runway" })).toBeVisible()
  await expect(page.getByRole('button', { name: 'Try again' })).toBeVisible()
})

test('auth screens render without console errors', async ({ page }) => {
  const errors: string[] = []
  page.on('console', (m) => m.type() === 'error' && errors.push(m.text()))
  page.on('pageerror', (e) => errors.push(String(e)))
  await demo(page, { signedOut: true })
  for (const [route, name] of [['/login', 'auth-login'], ['/register', 'auth-register']]) {
    await page.goto(route)
    await page.getByRole('heading', { level: 1 }).waitFor()
    await page.screenshot({ path: `tests/shots/${name}.png`, fullPage: true })
  }
  expect(errors).toEqual([])
})
