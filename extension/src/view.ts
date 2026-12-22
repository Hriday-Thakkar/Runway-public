// What the popup shows for a sync status (pure, unit tested). Words first, and status is never
// colour alone: every badge has a word (DESIGN.md section 9).

import type { Status } from './sync.ts'

export interface StatusView {
  tone: 'success' | 'info' | 'attention' | 'neutral'
  icon: 'check' | 'sync' | null
  badge: string
  line: string
  message: string | null
  showCanvasLogin: boolean
  syncing: boolean
  /** Show "Allow access" (Chrome has not granted the Canvas site yet) instead of "Sync now". */
  showAllow: boolean
  /** "Checked announcements 4 min ago", or null before the first check. */
  checkLine: string | null
}

const DAYS = ['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat']
const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']

/** "just now", "12 min ago", "3 h ago", or "Fri Dec 11" (DESIGN.md section 8 date style). */
export function relative(iso: string, now: Date): string {
  const then = new Date(iso)
  const minutes = Math.floor((now.getTime() - then.getTime()) / 60_000)
  if (minutes < 1) return 'just now'
  if (minutes < 60) return `${minutes} min ago`
  if (minutes < 24 * 60) return `${Math.floor(minutes / 60)} h ago`
  return `${DAYS[then.getDay()]} ${MONTHS[then.getMonth()]} ${then.getDate()}`
}

function classes(n: number): string {
  return n === 1 ? '1 class' : `${n} classes`
}

export function statusView(status: Status, canvasHost: string, now: Date): StatusView {
  return { ...phaseView(status, canvasHost, now), checkLine: status.lastCheckAt ? `Checked announcements ${relative(status.lastCheckAt, now)}` : null }
}

function phaseView(status: Status, canvasHost: string, now: Date): Omit<StatusView, 'checkLine'> {
  const last = status.lastSyncAt ? `Synced ${relative(status.lastSyncAt, now)}` : 'Not synced yet'
  const count = status.summary ? ` · ${classes(status.summary.courses)}` : ''
  switch (status.phase) {
    case 'syncing':
      return {
        tone: 'info',
        icon: 'sync',
        badge: 'Syncing',
        line: `Reading ${canvasHost}…`,
        message: null,
        showCanvasLogin: false,
        showAllow: false,
        syncing: true,
      }
    case 'signed_out':
      return {
        tone: 'attention',
        icon: null,
        badge: 'Log into Canvas',
        line: last + count,
        message: status.message,
        showCanvasLogin: true,
        showAllow: false,
        syncing: false,
      }
    case 'needs_access':
      return {
        tone: 'attention',
        icon: null,
        badge: 'Allow access',
        line: last + count,
        message: status.message,
        showCanvasLogin: false,
        showAllow: true,
        syncing: false,
      }
    case 'error':
      return {
        tone: 'attention',
        icon: null,
        badge: 'Will retry',
        line: last + count,
        message: status.message,
        showCanvasLogin: false,
        showAllow: false,
        syncing: false,
      }
    default:
      return {
        tone: status.lastSyncAt ? 'success' : 'neutral',
        icon: status.lastSyncAt ? 'check' : null,
        badge: status.lastSyncAt ? 'Synced' : 'Paired',
        line: status.lastSyncAt ? `${last.replace('Synced ', '')}${count}` : 'First sync starts in a moment',
        message: status.summary?.rateLimited ? 'Canvas asked Runway to slow down; the rest comes next sync.' : null,
        showCanvasLogin: false,
        showAllow: false,
        syncing: false,
      }
  }
}
