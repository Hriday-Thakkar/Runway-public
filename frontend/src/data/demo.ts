import type demoJson from '@design/data/demo-data.json'

// The demo data layer (`VITE_DEMO=1`: Playwright, screenshots, `npm run dev:demo`). The JSON is
// loaded with a dynamic import, so a real build only fetches it if demo mode is on; every module in
// `src/data/` calls the real API instead when `DEMO` is off (S5).
export type Runway = typeof demoJson
export type ClassData = Runway['classes'][number]
export type Assessment = Runway['assessments'][number]
export type PlanBlock = Runway['thisWeek']['blocks'][number]

export const CLASS_COLOR: Record<string, string> = {
  STAT: 'var(--class-stat)',
  ENGL: 'var(--class-engl)',
  MATH: 'var(--class-math)',
  CS: 'var(--class-cs)',
  ECON: 'var(--class-econ)',
}

/**
 * The demo JSON's `classes` are the Canvas state before Quiz 3 (the backend seed and its tests read them), but
 * every screen shows the moment after Quiz 3 (DESIGN §6, `stat301AfterQuiz3`): the class page already did.
 * Apply it here once so Home, Settings and the supporter screens agree with it (QA1 H5). Mom's avatar shows
 * "M", since "AO" matched no one (QA1). The JSON itself stays as the backend expects it.
 */
function asShown(d: Runway): Runway {
  const after = d.stat301AfterQuiz3
  const stat = (c: { key: string }) => c.key === 'STAT'
  const maya = d.supporterSummaries.st_maya
  return {
    ...d,
    classes: d.classes.map((c) => (stat(c) ? { ...c, grade: after.canvasGrade, confidence: after.confidence.after } : c)),
    sharing: { ...d.sharing, supporters: d.sharing.supporters.map((p) => (p.name === 'Mom' ? { ...p, initials: 'M' } : p)) },
    supporterSummaries: {
      ...d.supporterSummaries,
      st_maya: { ...maya, classes: maya.classes.map((c) => (stat(c) ? { ...c, grade: after.canvasGrade } : c)) },
    },
  }
}

let shown: Promise<Runway> | null = null

export function fetchRunway(): Promise<Runway> {
  // Real builds never ship the demo file: `import.meta.env.VITE_DEMO` is replaced at build time, so with it
  // unset this is `false ? import(…) : …` and the bundler drops the import and the demo chunk.
  shown ??=
    import.meta.env.VITE_DEMO === '1'
      ? import('@design/data/demo-data.json').then((m) => asShown(m.default as Runway))
      : Promise.reject(new Error('The demo data is only loaded in demo mode.'))
  return shown
}
