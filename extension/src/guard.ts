// Every request the extension makes goes through this guard. It may reach only the paired Canvas
// host over https and the paired Runway address; anything else is refused before the network is
// touched. URLs are always built from those two by our own code, so this is defence in depth: a
// bug in URL building (or a hostile link in Canvas text) can never send a request anywhere else.

import type { FetchLike } from './canvas/http.ts'

export interface Allowed {
  canvasHost: string | null
  runwayBase: string | null
}

export class BlockedRequest extends Error {}

/** True when `input` is on the paired Canvas host (https only) or on the Runway origin. */
export function isAllowed(input: string, allowed: Allowed): boolean {
  let url: URL
  try {
    url = new URL(input)
  } catch {
    return false
  }
  if (url.username || url.password) return false
  if (allowed.canvasHost !== null && url.protocol === 'https:' && url.host === allowed.canvasHost) return true
  return allowed.runwayBase !== null && url.origin === allowed.runwayBase
}

/**
 * Wrap a fetch so it refuses every URL outside the allowed origins. `allowed` is read on each call,
 * so pairing (which changes them) takes effect at once.
 */
export function guardedFetch(fetchImpl: FetchLike, allowed: () => Promise<Allowed>): FetchLike {
  return async (input, init) => {
    const origins = await allowed()
    if (!isAllowed(input, origins)) throw new BlockedRequest('Runway only talks to your Canvas site and to Runway.')
    const target = new URL(input).href
    return fetchImpl(target, init)
  }
}
