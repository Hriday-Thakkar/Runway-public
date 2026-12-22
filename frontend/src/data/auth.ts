// Sign-in (contract 3.1). Real calls through `api`, or an in-memory demo when `DEMO` is set.
import type { AcceptInviteRequest, AcceptInviteResponse, Me } from './contract'
import { api, ApiFailure, setCsrfToken } from './api'
import { DEMO } from './mode'
import { demoFlags, wait } from './demoFlags'
import { fetchRunway } from './demo'

export type AuthUser = Me['user']

// ---- Demo stand-in: signed in as the demo student unless `signedOut` is set ----
// Kept in sessionStorage so a reload behaves like the real session cookie.
const DEMO_KEY = 'runway.demoAuth'
/** Demo only: signing in with this address opens the supporter view. */
export const DEMO_SUPPORTER_EMAIL = 'advisor@example.com'
/** Demo only: signing in with this address opens the admin console. */
export const DEMO_ADMIN_EMAIL = 'admin@example.com'
const roleFor = (email: string) => {
  const e = email.trim().toLowerCase()
  return e === DEMO_SUPPORTER_EMAIL ? ('supporter' as const) : e === DEMO_ADMIN_EMAIL ? ('admin' as const) : ('student' as const)
}
type DemoSession = { signedIn: boolean; user: AuthUser | null; taken: string[]; role?: 'student' | 'supporter' | 'admin' }

function demoSession(): DemoSession {
  try {
    const saved = sessionStorage.getItem(DEMO_KEY)
    if (saved) return JSON.parse(saved) as DemoSession
  } catch {
    // fall through to a fresh session
  }
  return { signedIn: !demoFlags().signedOut, user: null, taken: [] }
}
const saveDemo = (s: DemoSession) => sessionStorage.setItem(DEMO_KEY, JSON.stringify(s))

async function demoMe(): Promise<Me | null> {
  if (demoFlags().fail === 'me') throw new ApiFailure(0, 'network', "Couldn't reach Runway.")
  const session = demoSession()
  if (!session.signedIn) return null
  const { student } = await fetchRunway()
  const role = session.role ?? demoFlags().role ?? 'student'
  const user = session.user ?? (role === 'supporter'
    ? { id: 'u_kelly', name: 'Kelly Brooks', initials: 'KB', role: 'supporter' as const, timezone: 'America/Chicago' }
    : role === 'admin'
    ? { id: 'u_admin', name: 'Runway Admin', initials: 'RA', role: 'admin' as const, timezone: 'America/Chicago' }
    : { id: 'u_demo', name: student.name, initials: student.initials, role: 'student' as const, year: student.year, major: student.major, timezone: 'America/Chicago' })
  return { user, csrfToken: 'demo', sync: { state: 'synced', lastSyncAt: student.lastSync }, needsYouCount: 0 }
}

function demoFail(action: string) {
  const fail = demoFlags().fail
  if (fail === `${action}-network`) throw new ApiFailure(0, 'network', "Couldn't reach Runway.")
  if (fail === `${action}-limit`) throw new ApiFailure(429, 'rate_limited', 'Too many requests. Try again shortly.')
  if (fail === action && action === 'login') throw new ApiFailure(401, 'invalid_credentials', "That email and password don't match.")
  if (fail === action) throw new ApiFailure(500, 'request_failed', "That request couldn't be completed.")
}

const initialsOf = (name: string) => {
  const w = name.trim().split(/\s+/)
  return (w.length === 1 ? w[0][0] : w[0][0] + w[w.length - 1][0]).toUpperCase()
}

// ---- Public functions (S5 keeps these signatures) ----

/** Who is signed in, or null when nobody is (401 `not_signed_in`). Other failures throw. */
export async function fetchMe(): Promise<Me | null> {
  if (DEMO) return demoMe()
  try {
    const me = await api<Me>('/auth/me')
    setCsrfToken(me.csrfToken)
    return me
  } catch (e) {
    if (e instanceof ApiFailure && e.status === 401) return null
    throw e
  }
}

export async function login(email: string, password: string): Promise<void> {
  if (DEMO) {
    await wait(300)
    demoFail('login')
    // Demo: the advisor account is the supporter (Kelly Brooks), the admin account is the admin; any other email is the student.
    saveDemo({ ...demoSession(), signedIn: true, role: roleFor(email) })
    return
  }
  await api('/auth/login', { method: 'POST', body: { email, password } })
}

/** Creates the account. It does not sign in: call `login` next (contract 3.1). */
export async function register(name: string, email: string, password: string): Promise<void> {
  if (DEMO) {
    await wait(300)
    demoFail('register')
    const key = email.trim().toLowerCase()
    const session = demoSession()
    if (demoFlags().fail === 'register-taken' || session.taken.includes(key)) {
      throw new ApiFailure(400, 'validation_failed', "That email can't be used. If you have an account, sign in instead.", ['email'])
    }
    const user: AuthUser = { id: 'u_new', name: name.trim(), initials: initialsOf(name), role: 'student', timezone: 'America/Chicago' }
    saveDemo({ ...session, user, taken: [...session.taken, key] })
    return
  }
  await api('/auth/register', { method: 'POST', body: { name, email, password } })
}

/**
 * POST /api/invites/{code}/accept. `account` is the supporter account to create when nobody is signed
 * in; a signed-in supporter sends none. Either way the person is a signed-in supporter afterwards.
 */
export async function acceptInvite(code: string, account: AcceptInviteRequest | null): Promise<AcceptInviteResponse> {
  if (DEMO) {
    await wait(300)
    demoFail('join')
    const flag = demoFlags().fail
    if (flag === 'join-unknown') throw new ApiFailure(404, 'not_found', "We couldn't find that.")
    if (flag === 'join-taken') throw new ApiFailure(400, 'validation_failed', "That email can't be used. If you have an account, sign in first.", ['email'])
    const session = demoSession()
    if (session.signedIn && (session.role ?? demoFlags().role ?? 'student') !== 'supporter') throw new ApiFailure(403, 'wrong_role', 'Sign out, then open the invite link again.')
    const { student } = await fetchRunway()
    const name = account?.name.trim() || 'Kelly Brooks'
    const user = { id: 'u_new', name, initials: initialsOf(name), role: 'supporter' as const, timezone: 'America/Chicago' }
    saveDemo({ ...session, signedIn: true, role: 'supporter', user: session.signedIn ? session.user : user })
    return { user, student: { name: student.name } }
  }
  return api<AcceptInviteResponse>(`/invites/${encodeURIComponent(code)}/accept`, { method: 'POST', body: account ?? undefined })
}

export async function logout(): Promise<void> {
  if (DEMO) {
    await wait(300)
    demoFail('logout')
    saveDemo({ ...demoSession(), signedIn: false, user: null, role: undefined })
    return
  }
  await api('/auth/logout', { method: 'POST' })
  setCsrfToken('')
}
