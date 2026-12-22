// Test-only switches for the demo data layer, read from sessionStorage 'runway.demo' (Playwright
// sets them with addInitScript). The real API (S5) ignores them; screens never read them.
export type DemoFlags = {
  /**
   * Make one action throw: notifications 'undo' | 'redo' | …, plan 'done' | 'skip' | 'move' | 'restore',
   * connect 'pair-code' | 'progress', glance 'glance' | 'preview', auth 'login' (wrong password) | 'login-limit' |
   * 'login-network' | 'register' | 'register-taken' | 'logout' | 'me' (API unreachable), settings 'settings' |
   * 'sharing' | 'autonomy' | 'files' | 'device' | 'invite' | 'revoke' | 'export' | 'delete', supporter 'roster' | 'summary' | 'note', admin 'stats' | 'runs' | 'trace' | 'held' | 'release' |
   * 'discard' | 'usage' | 'evals', class 'class' | 'confidence' | 'goal' | 'source' | 'revision'.
   */
  fail?: string
  /** Notifications: no cards at all. */
  empty?: boolean
  /** Delay every demo read by this many ms (loading states). */
  delayMs?: number
  /** Notifications: every explanation is unavailable (AI down). */
  basic?: boolean
  /** Plan: no blocks and no events. */
  emptyPlan?: boolean
  /** Plan: block reasons unavailable (AI down). */
  basicWhy?: boolean
  /** Plan: nothing was cut or moved (no banner). */
  allFits?: boolean
  /** Plan: a quiet note is set. */
  quietNote?: string
  /** Connect: where the demo session starts. Default 'syncing' (the mock-up: paired, mid-sync). */
  connect?: 'new' | 'syncing' | 'done' | 'failed'
  /** Connect: the first sync stays on the mock-up frame (screenshots). */
  syncFrozen?: boolean
  /** Week at a glance: no lanes in any week. */
  emptyGlance?: boolean
  /** Auth: start signed out. */
  signedOut?: boolean
  /** Settings: nobody can see the summary yet, and the view log is empty. */
  noSupporters?: boolean
  /** Auth: sign in as this role (default student). 'supporter' = Kelly Brooks, academic advisor. */
  role?: 'student' | 'supporter' | 'admin'
  /** Supporter: nobody shares with you yet. */
  noStudents?: boolean
  /** Supporter: Maya also shares grades. */
  supporterGrades?: boolean
  /** Admin: nothing is held for review. */
  noHeld?: boolean
}

export function demoFlags(): DemoFlags {
  try {
    return JSON.parse(sessionStorage.getItem('runway.demo') ?? '{}') as DemoFlags
  } catch {
    return {}
  }
}

export const wait = (ms: number) => new Promise((r) => setTimeout(r, ms))
