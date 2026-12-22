import { test } from '@playwright/test'
import { mkdirSync } from 'node:fs'

// Screens that exist so far: route -> mock-up file name.
const SCREENS: Record<string, string> = {
  '/': '02-home',
  '/notifications': '05-notifications',
  '/plan': '04-plan',
  '/plan/glance': '04b-week-at-a-glance',
  '/classes/stat': '03-class-stat301',
  '/classes': 'classes-list',
  '/connect': '01-connect',
  '/settings': '07-settings-sharing',
  '/supporter': '08a-supporter-roster',
  '/supporter/students/st_maya': '08b-supporter-summary',
  '/admin': '09-admin',
}

// Demo switches per route, so the screenshot shows the mock-up's moment (src/data/demoFlags.ts).
const FLAGS: Record<string, Record<string, unknown>> = {
  '/connect': { syncFrozen: true },
  '/supporter': { role: 'supporter' },
  '/supporter/students/st_maya': { role: 'supporter' },
  '/admin': { role: 'admin' },
}

mkdirSync('tests/shots', { recursive: true })

for (const [route, name] of Object.entries(SCREENS)) {
  test(`screenshot ${name}`, async ({ page }) => {
    const errors: string[] = []
    page.on('console', (m) => m.type() === 'error' && errors.push(m.text()))
    page.on('pageerror', (e) => errors.push(String(e)))
    const flags = FLAGS[route]
    if (flags) await page.addInitScript((f) => sessionStorage.setItem('runway.demo', JSON.stringify(f)), flags)
    await page.goto(route)
    await page.waitForSelector('nav[aria-label="Main"], nav[aria-label="Setup"], nav[aria-label="Supporter"], nav[aria-label="Admin"]')
    await page.waitForTimeout(300)
    await page.screenshot({ path: `tests/shots/${name}.png`, fullPage: true })
    if (errors.length) throw new Error(`console errors: ${errors.join('\n')}`)
  })
}
