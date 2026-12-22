// The two alarms (contract 3.2): the full sync every 30 minutes and the announcement check every
// 15. Created only when missing, so a service-worker restart does not push the next run back.

import { CHECK_EVERY_MINUTES, SYNC_EVERY_MINUTES } from './sync.ts'

export const ALARM_SYNC = 'runway-sync'
export const ALARM_CHECK = 'announcement-check'

/** The slice of `chrome.alarms` used here (so tests can pass a fake). */
export interface AlarmsApi {
  get(name: string): Promise<unknown>
  create(name: string, info: { periodInMinutes: number }): Promise<void> | void
  clear(name: string): Promise<boolean>
}

export const SCHEDULE: ReadonlyArray<readonly [string, number]> = [
  [ALARM_SYNC, SYNC_EVERY_MINUTES],
  [ALARM_CHECK, CHECK_EVERY_MINUTES],
]

export async function ensureAlarms(alarms: AlarmsApi): Promise<void> {
  for (const [name, periodInMinutes] of SCHEDULE) {
    if (!(await alarms.get(name))) await alarms.create(name, { periodInMinutes })
  }
}

export async function stopAlarms(alarms: AlarmsApi): Promise<void> {
  for (const [name] of SCHEDULE) await alarms.clear(name)
}
