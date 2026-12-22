import { expect, test, type Page } from '@playwright/test'
import AxeBuilder from '@axe-core/playwright'
import { audit } from './a11y-audit.ts'

// A11y pass: every screen, plus its dialogs, drawers, loading and error states, has no findings from
// axe-core (WCAG 2.0/2.1/2.2 A and AA, plus best practice) or from tests/a11y-audit.ts (names, labels,
// headings, landmarks, ids, SVGs, target size, contrast), no console errors, its own page title, and a
// visible focus ring on every Tab stop.

const AXE_TAGS = ['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa', 'wcag22aa', 'best-practice']

/** axe violations as short "rule: target" lines, so a failure says what broke and where. */
async function axe(page: Page) {
  const r = await new AxeBuilder({ page }).withTags(AXE_TAGS).analyze()
  return r.violations.flatMap((v) => v.nodes.map((n) => `${v.id}: ${n.target.join(' ')}`))
}

async function at(page: Page, path: string, flags: Record<string, unknown> = {}) {
  const errors: string[] = []
  page.on('console', (m) => m.type() === 'error' && errors.push(m.text()))
  page.on('pageerror', (e) => errors.push(String(e)))
  await page.addInitScript((f) => sessionStorage.setItem('runway.demo', JSON.stringify(f)), flags)
  await page.goto(path)
  await expect(page.getByRole('heading', { level: 1 }).first()).toBeVisible()
  await page.waitForTimeout(400)
  return errors
}

const SCREENS: { path: string; title: string; flags?: Record<string, unknown> }[] = [
  { path: '/', title: 'Home · Runway' },
  { path: '/plan', title: 'Plan · Runway' },
  { path: '/plan/glance', title: 'Week at a glance · Runway' },
  { path: '/classes', title: 'Classes · Runway' },
  { path: '/classes/stat', title: 'STAT 301 · Runway' },
  { path: '/notifications', title: 'Notifications · Runway' },
  { path: '/study-buddy', title: 'Study Buddy · Runway' },
  { path: '/connect', title: 'Connect Canvas · Runway', flags: { syncFrozen: true } },
  { path: '/settings', title: 'Settings · Sharing · Runway' },
  { path: '/settings/connections', title: 'Settings · Connections · Runway' },
  { path: '/settings/autonomy', title: 'Settings · Autonomy · Runway' },
  { path: '/settings/privacy', title: 'Settings · Privacy and data · Runway' },
  { path: '/login', title: 'Sign in · Runway', flags: { signedOut: true } },
  { path: '/register', title: 'Create your account · Runway', flags: { signedOut: true } },
  { path: '/join', title: 'Enter a code from a student · Runway', flags: { signedOut: true } },
  { path: '/supporter', title: 'Students who share with you · Runway', flags: { role: 'supporter' } },
  { path: '/supporter/students/st_maya', title: "How Maya's term is going · Runway", flags: { role: 'supporter' } },
  { path: '/admin', title: 'Admin · Agent runs · Runway', flags: { role: 'admin' } },
  { path: '/admin/held', title: 'Admin · Held for review · Runway', flags: { role: 'admin' } },
  { path: '/admin/usage', title: 'Admin · Model usage · Runway', flags: { role: 'admin' } },
  { path: '/admin/evals', title: 'Admin · Evaluation · Runway', flags: { role: 'admin' } },
  { path: '/no-such-page', title: 'Page not found · Runway' },
  { path: '/classes/nonexistent', title: 'Class not found · Runway' },
]

for (const s of SCREENS) {
  test(`${s.path}: no axe or audit findings, no console errors, own title`, async ({ page }) => {
    const errors = await at(page, s.path, s.flags)
    expect(await page.evaluate(audit)).toEqual([])
    expect(await axe(page)).toEqual([])
    await expect(page).toHaveTitle(s.title)
    expect(errors).toEqual([])
  })
}

const STATES: { name: string; path: string; flags?: Record<string, unknown>; open: (p: Page) => Promise<void> }[] = [
  { name: 'plan block drawer', path: '/plan', open: (p) => p.locator('.blk').first().click() },
  { name: 'announcement drawer', path: '/notifications', open: (p) => p.getByRole('button', { name: 'See full announcement' }).first().click() },
  { name: 'class source drawer', path: '/classes/stat', open: (p) => p.locator('.srclink').first().click() },
  { name: 'goal saved', path: '/classes/stat', open: async (p) => { await p.getByRole('button', { name: 'A', exact: true }).click(); await p.getByRole('button', { name: 'Save goal' }).click(); await p.getByText('is now rated against your A goal.').waitFor() } },
  { name: 'goal save error', path: '/classes/stat', flags: { fail: 'goal' }, open: async (p) => { await p.getByRole('button', { name: 'A', exact: true }).click(); await p.getByRole('button', { name: 'Save goal' }).click(); await p.getByText("Couldn't save your goal. Nothing changed. Try again.").waitFor() } },
  { name: 'revoke dialog', path: '/settings', open: (p) => p.getByRole('button', { name: 'Revoke Mom' }).click() },
  { name: 'delete dialog', path: '/settings/privacy', open: (p) => p.getByRole('button', { name: 'Delete everything…' }).click() },
  { name: 'discard dialog', path: '/admin', flags: { role: 'admin' }, open: (p) => p.getByRole('button', { name: /^Discard/ }).first().click() },
  { name: 'invite field error', path: '/settings', open: async (p) => { await p.getByLabel('Their email (optional)').fill('x'); await p.getByRole('button', { name: 'Create code' }).click() } },
  { name: 'invite code shown', path: '/settings', open: async (p) => { await p.getByRole('button', { name: 'Create code' }).click(); await p.getByTestId('invite-code').waitFor() } },
  { name: 'join field errors', path: '/join', flags: { signedOut: true }, open: (p) => p.getByRole('button', { name: 'Create account and join' }).click() },
  { name: 'sign-in field errors', path: '/login', flags: { signedOut: true }, open: (p) => p.getByRole('button', { name: 'Sign in' }).click() },
  { name: 'notifications loading', path: '/notifications', flags: { delayMs: 4000 }, open: async () => {} },
  { name: 'settings load error', path: '/settings', flags: { fail: 'sharing' }, open: (p) => p.getByText("Couldn't load sharing. Try again.").waitFor() },
  { name: 'admin load error', path: '/admin', flags: { role: 'admin', fail: 'runs' }, open: (p) => p.getByText("Couldn't load recent runs. Try again.").waitFor() },
]

for (const s of STATES) {
  test(`state: ${s.name} has no axe or audit findings`, async ({ page }) => {
    page.setDefaultTimeout(6000)
    const errors = await at(page, s.path, s.flags)
    await s.open(page)
    await page.waitForTimeout(500)
    expect(await page.evaluate(audit)).toEqual([])
    expect(await axe(page)).toEqual([])
    expect(errors).toEqual([])
  })
}

for (const path of ['/', '/plan', '/settings', '/admin']) {
  test(`${path}: every Tab stop shows a focus ring`, async ({ page }) => {
    await at(page, path, path === '/admin' ? { role: 'admin' } : {})
    const missing: string[] = []
    for (let i = 0; i < 40; i++) {
      await page.keyboard.press('Tab')
      const r = await page.evaluate(() => {
        const el = document.activeElement as HTMLElement | null
        if (!el || el === document.body) return null
        const cs = getComputedStyle(el)
        const ring = (cs.outlineStyle !== 'none' && parseFloat(cs.outlineWidth) > 0) || (cs.boxShadow !== '' && cs.boxShadow !== 'none')
        const host = el.closest('.card-link-host')
        return { el: el.outerHTML.slice(0, 100), ok: ring || (host ? getComputedStyle(host).outlineStyle !== 'none' : false) }
      })
      if (!r) break
      if (!r.ok) missing.push(r.el)
    }
    expect(missing).toEqual([])
  })
}

test('route changes are announced to screen readers', async ({ page }) => {
  await at(page, '/')
  const announcer = page.locator('[data-route-announcer]')
  await expect(announcer).toHaveAttribute('aria-live', 'polite')
  await page.getByRole('navigation', { name: 'Main' }).getByRole('link', { name: 'Plan' }).click()
  await expect(announcer).toHaveText('Plan · Runway')
})
