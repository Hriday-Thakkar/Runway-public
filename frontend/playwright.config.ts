import { defineConfig } from '@playwright/test'

// Visual checks: full-page screenshots at 1440x900 (2x) compared by eye and by pixel diff
// against design/mockups/png. See tests/screens.spec.ts.
export default defineConfig({
  testDir: './tests',
  testMatch: '**/*.spec.ts', // tests/unit/*.test.ts belong to Vitest
  outputDir: './tests/.results',
  use: { baseURL: 'http://localhost:5173', viewport: { width: 1440, height: 900 }, deviceScaleFactor: 2 },
  projects: [
    // VITE_DEMO=1: the in-memory demo data layer, so tests never need the backend.
    { name: 'demo', testIgnore: '**/real-api.spec.ts' },
    // Real-mode data layer (S5) on its own port; tests/real-api.spec.ts answers every /api call with page.route.
    { name: 'real-api', testMatch: '**/real-api.spec.ts', use: { baseURL: 'http://localhost:5176' } },
  ],
  webServer: [
    { command: 'npm run dev -- --strict-port', url: 'http://localhost:5173', reuseExistingServer: true, env: { VITE_DEMO: '1' } },
    { command: 'npm run dev -- --port 5176 --strict-port', url: 'http://localhost:5176', reuseExistingServer: true, env: { VITE_DEMO: '' } },
  ],
})
