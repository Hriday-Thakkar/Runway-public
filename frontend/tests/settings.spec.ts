import { expect, test, type Page } from '@playwright/test'

/** Demo-only switches read by src/data/settings.ts (never used by the real API). */
async function demo(page: Page, flags: Record<string, unknown>) {
  await page.addInitScript((f) => sessionStorage.setItem('runway.demo', JSON.stringify(f)), flags)
}

const invite = (page: Page) => page.getByRole('region', { name: 'Share with a supporter' })
const people = (page: Page) => page.getByRole('region', { name: 'People who can see your summary' })
const stores = (page: Page) => page.getByRole('region', { name: 'What Runway stores' })

test('Sharing is the default section and reads the sharing data', async ({ page }) => {
  await page.goto('/settings')
  await expect(page.getByRole('heading', { level: 1, name: 'Sharing' })).toBeVisible()
  await expect(page.getByRole('navigation', { name: 'Settings' }).getByRole('link', { name: 'Sharing' })).toHaveAttribute('aria-current', 'page')
  await expect(people(page)).toContainText('Mom · Parent')
  await expect(people(page)).toContainText('Sees status and schedule · Last viewed Tue 8:14 pm')
  await expect(people(page).getByRole('list', { name: 'VIEW LOG' }).getByRole('listitem')).toHaveText([
    'Mom viewed your summary · Tue 8:14 pm',
    'Mom viewed your summary · Sun 7:02 pm',
    'Mom accepted your invite · Fri Nov 20',
  ])
  await expect(invite(page)).toContainText('Never shareable: instructor feedback, emails.')
  await expect(invite(page).getByLabel('Their email')).toHaveValue('')
})

test('no email connector, and the provider is Gemini on Vertex AI', async ({ page }) => {
  await page.goto('/settings')
  await expect(stores(page)).toContainText('AI provider: Gemini on Vertex AI.')
  await expect(stores(page).getByRole('rowheader')).toHaveText(['Canvas', 'Canvas calendar', 'Your plan'])
  await expect(page.getByText(/gmail|anthropic/i)).toHaveCount(0)
})

test('scopes default to Status only; the Grades warning is always visible', async ({ page }) => {
  await page.goto('/settings')
  const sw = (name: string) => invite(page).getByRole('switch', { name })
  await expect(sw('Status')).toHaveAttribute('aria-checked', 'true')
  await expect(sw('Schedule')).toHaveAttribute('aria-checked', 'false')
  await expect(sw('Grades')).toHaveAttribute('aria-checked', 'false')
  const warning = invite(page).getByText('Grades can feel like pressure. Only turn this on if you want to.')
  await expect(warning).toBeVisible()
  await sw('Grades').click()
  await expect(sw('Grades')).toHaveAttribute('aria-checked', 'true')
  await expect(warning).toBeVisible()
  await sw('Grades').focus()
  await page.keyboard.press('Space')
  await expect(sw('Grades')).toHaveAttribute('aria-checked', 'false')
  await expect(warning).toBeVisible()
})

test('Create code: an optional email is checked inline, then the code shows once with Copy', async ({ page, context }) => {
  await context.grantPermissions(['clipboard-read', 'clipboard-write'])
  await page.goto('/settings')
  const email = invite(page).getByLabel('Their email (optional)')
  await email.fill('abc')
  await invite(page).getByRole('button', { name: 'Create code' }).click()
  await expect(invite(page).getByText('Enter an email address like name@example.com.')).toBeVisible()
  await expect(email).toBeFocused()
  await expect(email).toHaveAttribute('aria-invalid', 'true')
  await expect(email).toHaveCSS('border-top-color', 'rgb(228, 30, 63)')

  // No email is fine: anyone with the code can use it.
  await email.fill('')
  await invite(page).getByRole('radio', { name: 'Advisor' }).click()
  await invite(page).getByRole('button', { name: 'Create code' }).click()
  const made = invite(page).getByRole('group', { name: 'Invite code' })
  await expect(made.getByText('Code for your advisor')).toBeVisible()
  await expect(made.getByTestId('invite-code')).toHaveText(/^[A-HJKMNP-Z2-9]{5}-[A-HJKMNP-Z2-9]{5}$/)
  await expect(made.getByText(/It works once, until Mon Dec 7\./)).toBeVisible()
  await expect(made.getByRole('button', { name: 'Copy code' })).toBeFocused()
  await expect(email).not.toHaveAttribute('aria-invalid', 'true')

  await made.getByRole('button', { name: 'Copy code' }).click()
  await expect(page.getByRole('status').filter({ hasText: 'Code copied' })).toBeVisible()
  expect(await page.evaluate(() => navigator.clipboard.readText())).toBe(await made.getByTestId('invite-code').textContent())
  await made.getByRole('button', { name: 'Copy link' }).click()
  expect(await page.evaluate(() => navigator.clipboard.readText())).toMatch(/\/join\/[A-Z0-9]{5}-[A-Z0-9]{5}$/)
  await expect(people(page).getByText('Anyone with the code · Advisor')).toBeVisible()
})

test('a code made for an email says so', async ({ page }) => {
  await page.goto('/settings')
  await invite(page).getByLabel('Their email (optional)').fill('parent@example.com')
  await invite(page).getByRole('button', { name: 'Create code' }).click()
  await expect(invite(page).getByText('Code for your parent (parent@example.com only)')).toBeVisible()
  await expect(invite(page).getByLabel('Their email (optional)')).toHaveValue('')
})

test('relationship pills are a radio group that arrow keys move through', async ({ page }) => {
  await page.goto('/settings')
  const parent = invite(page).getByRole('radio', { name: 'Parent' })
  await expect(parent).toHaveAttribute('aria-checked', 'true')
  await parent.click()
  // Radix moves focus on a timeout and only checks the item if the arrow key is still down, as a real key press is.
  await page.keyboard.down('ArrowRight')
  await page.waitForTimeout(50)
  await page.keyboard.up('ArrowRight')
  await expect(invite(page).getByRole('radio', { name: 'Advisor' })).toHaveAttribute('aria-checked', 'true')
  await expect(invite(page).getByRole('radio', { name: 'Advisor' })).toBeFocused()
})

test('invite failure keeps the form and says so', async ({ page }) => {
  await demo(page, { fail: 'invite' })
  await page.goto('/settings')
  await invite(page).getByLabel('Their email (optional)').fill('parent@example.com')
  await invite(page).getByRole('button', { name: 'Create code' }).click()
  await expect(invite(page).getByRole('alert')).toHaveText("Couldn't create the code. Try again.")
  await expect(invite(page).getByLabel('Their email (optional)')).toHaveValue('parent@example.com')
  await expect(invite(page).getByRole('group', { name: 'Invite code' })).toHaveCount(0)
})

test('Revoke asks first; Cancel changes nothing; confirming removes the row and logs it', async ({ page }) => {
  await page.goto('/settings')
  const revoke = people(page).getByRole('button', { name: 'Revoke Mom' })
  await revoke.click()
  let dialog = page.getByRole('dialog', { name: 'Stop sharing with Mom?' })
  await expect(dialog).toContainText("She won't see your summary anymore.")
  await dialog.getByRole('button', { name: 'Cancel' }).click()
  await expect(dialog).toHaveCount(0)
  await expect(revoke).toBeFocused()
  await expect(people(page)).toContainText('Mom · Parent')

  await revoke.click()
  dialog = page.getByRole('dialog', { name: 'Stop sharing with Mom?' })
  await dialog.getByRole('button', { name: 'Stop sharing' }).click()
  await expect(dialog).toHaveCount(0)
  await expect(people(page)).toContainText('Nobody can see your summary yet.')
  await expect(people(page).getByRole('list', { name: 'VIEW LOG' }).getByRole('listitem').first()).toHaveText('You stopped sharing with Mom · Today 9:24 am')
})

test('revoke failure keeps the row and shows the inline line', async ({ page }) => {
  await demo(page, { fail: 'revoke' })
  await page.goto('/settings')
  await people(page).getByRole('button', { name: 'Revoke Mom' }).click()
  const dialog = page.getByRole('dialog', { name: 'Stop sharing with Mom?' })
  await dialog.getByRole('button', { name: 'Stop sharing' }).click()
  await expect(dialog.getByRole('alert')).toHaveText("Couldn't stop sharing. Nothing changed. Try again.")
  await page.keyboard.press('Escape')
  await expect(people(page)).toContainText('Mom · Parent')
})

test('nobody shared yet: plain empty lines, no blank card', async ({ page }) => {
  await demo(page, { noSupporters: true })
  await page.goto('/settings')
  await expect(people(page)).toContainText('Nobody can see your summary yet. Invite someone above when you want to.')
  await expect(people(page)).toContainText('No one has viewed your summary.')
})

test('Delete everything needs DELETE typed exactly, then signs out', async ({ page }) => {
  await page.goto('/settings/privacy')
  await expect(page.getByRole('heading', { level: 1, name: 'Privacy and data' })).toBeVisible()
  const open = stores(page).getByRole('button', { name: 'Delete everything…' })
  await open.click()
  let dialog = page.getByRole('dialog', { name: 'Delete everything?' })
  const field = dialog.getByLabel('Type DELETE to confirm')
  const confirm = dialog.getByRole('button', { name: 'Delete everything' })
  await expect(confirm).toBeDisabled()
  for (const wrong of ['delete', ' DELETE ', 'DELET']) {
    await field.fill(wrong)
    await expect(confirm).toBeDisabled()
  }
  await field.fill('DELETE')
  await expect(confirm).toBeEnabled()
  await page.keyboard.press('Escape')
  await expect(dialog).toHaveCount(0)
  await expect(open).toBeFocused()

  await open.click()
  dialog = page.getByRole('dialog', { name: 'Delete everything?' })
  await expect(dialog.getByLabel('Type DELETE to confirm')).toHaveValue('')
  await expect(dialog.getByRole('button', { name: 'Delete everything' })).toBeDisabled()
  await dialog.getByLabel('Type DELETE to confirm').fill('DELETE')
  await dialog.getByRole('button', { name: 'Delete everything' }).click()
  await expect(page).toHaveURL(/\/login$/)
  await expect(page.getByRole('status').filter({ hasText: "Everything Runway stored about you is deleted, and you're signed out." })).toBeVisible()
})

test('delete failure says nothing was deleted', async ({ page }) => {
  await demo(page, { fail: 'delete' })
  await page.goto('/settings/privacy')
  await stores(page).getByRole('button', { name: 'Delete everything…' }).click()
  const dialog = page.getByRole('dialog', { name: 'Delete everything?' })
  await dialog.getByLabel('Type DELETE to confirm').fill('DELETE')
  await dialog.getByRole('button', { name: 'Delete everything' }).click()
  await expect(dialog.getByRole('alert')).toHaveText("Couldn't delete your data. Nothing was deleted. Try again.")
  await expect(page).toHaveURL(/\/settings\/privacy$/)
})

test('Download my data saves a JSON file', async ({ page }) => {
  await page.goto('/settings/privacy')
  const [file] = await Promise.all([page.waitForEvent('download'), stores(page).getByRole('button', { name: 'Download my data' }).click()])
  expect(file.suggestedFilename()).toBe('runway-my-data.json')
})

test('Autonomy saves on change and says so', async ({ page }) => {
  await page.goto('/settings/autonomy')
  const tell = page.getByRole('radio', { name: 'Do it and tell me' })
  const ask = page.getByRole('radio', { name: 'Ask me first' })
  await expect(tell).toHaveAttribute('aria-checked', 'true')
  await ask.click()
  await expect(ask).toHaveAttribute('aria-checked', 'true')
  await expect(page.getByRole('status').filter({ hasText: 'Saved until you reload.' })).toBeVisible()
  await expect(page.getByText('Your plan only changes after you say yes.')).toBeVisible()
})

test('Autonomy save failure keeps the old choice', async ({ page }) => {
  await demo(page, { fail: 'autonomy' })
  await page.goto('/settings/autonomy')
  await page.getByRole('radio', { name: 'Ask me first' }).click()
  await expect(page.getByRole('status').filter({ hasText: "Couldn't save. Your setting didn't change. Try again." })).toBeVisible()
  await expect(page.getByRole('radio', { name: 'Do it and tell me' })).toHaveAttribute('aria-checked', 'true')
})

test('Connections lists the paired browser; Remove asks first; account card is here', async ({ page }) => {
  await page.goto('/settings/connections')
  await expect(page.getByRole('heading', { level: 1, name: 'Connections' })).toBeVisible()
  await expect(page.getByText('It never sees your Canvas password.')).toBeVisible()
  const remove = page.getByRole('button', { name: 'Remove Chrome on MacBook' })
  await remove.click()
  const dialog = page.getByRole('dialog', { name: 'Remove Chrome on MacBook?' })
  await dialog.getByRole('button', { name: 'Remove' }).click()
  await expect(dialog).toHaveCount(0)
  await expect(page.getByText("No browser is paired, so Runway can't read Canvas right now.")).toBeVisible()
  await expect(page.getByRole('link', { name: 'Pair a browser' })).toHaveAttribute('href', '/connect')
  await expect(page.getByRole('region', { name: 'Account' })).toContainText('Signed in as Maya Okafor · Student')
})

test('keyboard: the sub-nav moves between sections', async ({ page }) => {
  await page.goto('/settings')
  await page.getByRole('navigation', { name: 'Settings' }).getByRole('link', { name: 'Autonomy' }).focus()
  await page.keyboard.press('Enter')
  await expect(page).toHaveURL(/\/settings\/autonomy$/)
  await expect(page.getByRole('heading', { level: 1, name: 'Autonomy' })).toBeVisible()
})

test('load failure shows the inline error with Try again', async ({ page }) => {
  await demo(page, { fail: 'sharing' })
  await page.goto('/settings')
  await expect(page.getByRole('alert').filter({ hasText: "Couldn't load sharing. Try again." })).toBeVisible({ timeout: 5000 })
})
