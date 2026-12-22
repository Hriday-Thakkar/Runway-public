import { ApiFailure } from '@/data/api'

/** One line of copy for a failed sign-in, sign-up or sign-out (never raw error text). */
export function authErrorLine(e: unknown, action: 'sign in' | 'create your account' | 'sign out'): string {
  if (e instanceof ApiFailure) {
    if (e.code === 'invalid_credentials') return "That email and password don't match."
    if (e.code === 'rate_limited') return 'Too many tries. Wait a few minutes, then try again.'
    if (e.code === 'csrf_failed') return 'Reload the page and try again.'
    if (e.code === 'network') return `Couldn't reach Runway, so we couldn't ${action}. Check your connection and try again.`
  }
  return `Couldn't ${action}. Try again.`
}

export const EMAIL_SHAPE = /^[^@\s]+@[^@\s]+\.[^@\s]+$/
