// Messages between the popup and the background worker. The device token never leaves the
// background worker: the popup only learns whether the browser is paired.

import type { Status } from './sync.ts'

export type Request =
  | { type: 'getState' }
  | { type: 'pair'; code: string; runwayBase: string; canvasHost: string }
  | { type: 'sync' }
  | { type: 'unpair' }

export interface PublicState {
  runwayBase: string | null
  canvasHost: string | null
  paired: boolean
  status: Status
}

export type Reply = { ok: true; state: PublicState } | { ok: false; message: string; state: PublicState }
