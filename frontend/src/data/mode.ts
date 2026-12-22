/**
 * `VITE_DEMO=1` runs the app on the in-memory demo data layer (Playwright, screenshots, working
 * without a backend: `npm run dev:demo`). Without it, sign-in talks to the real API through the
 * Vite `/api` proxy, and so does every other screen (S5).
 */
export const DEMO = import.meta.env.VITE_DEMO === '1'

/**
 * True when the student pages run on the in-memory demo data layer: a change lasts until reload and other pages
 * don't follow it. Success messages then say what really happened, and the nav shows "Demo · resets on reload"
 * (QA1 report, C3 and the false "Saved" / "Invite sent" lines). With the real API (S5) it is false and the real
 * wording is used.
 */
export const LOCAL_ONLY = DEMO

/** Added to a success line when nothing outside this page changed. */
export const DEMO_TAIL = "This demo doesn't change your plan yet."
