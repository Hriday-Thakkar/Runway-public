// The service worker: the full sync every 30 minutes, when the student opens Canvas and on
// "Sync now"; the announcement check every 15 minutes. All logic is in `sync.ts`; this file only
// connects it to Chrome.

import type { PublicState, Reply, Request } from './messages.ts'
import { guardedFetch, type Allowed } from './guard.ts'
import { normalizeCanvasHost, normalizeRunwayBase, RunwayError } from './runway.ts'
import { ensureAlarms, stopAlarms, ALARM_CHECK, ALARM_SYNC } from './alarms.ts'
import {
  EMPTY_STATUS,
  pairDevice,
  runCheck,
  runSync,
  shouldSyncOnCanvasOpen,
  unpair,
  type Deps,
  type Saved,
  type Store,
} from './sync.ts'

const store: Store = {
  async get() {
    const saved = await chrome.storage.local.get(['runwayBase', 'canvasHost', 'deviceToken', 'courses', 'uploadedFiles', 'status'])
    return {
      runwayBase: (saved.runwayBase as string | undefined) ?? null,
      canvasHost: (saved.canvasHost as string | undefined) ?? null,
      deviceToken: (saved.deviceToken as string | undefined) ?? null,
      courses: (saved.courses as Saved['courses'] | undefined) ?? [],
      uploadedFiles: (saved.uploadedFiles as Saved['uploadedFiles'] | undefined) ?? {},
      // Older saved statuses lack newer fields: fill them from the empty status.
      status: { ...EMPTY_STATUS, ...(saved.status as Partial<Saved['status']> | undefined) },
    }
  },
  async set(patch) {
    await chrome.storage.local.set(patch)
  },
}

// While a pair request runs, the addresses being paired (not yet stored) are the allowed ones.
let pairing: Allowed | null = null

const deps: Deps = {
  // The browser's fetch, limited to the paired Canvas host and Runway address (guard.ts).
  fetch: guardedFetch(globalThis.fetch.bind(globalThis), async () => pairing ?? (await store.get())),
  store,
  now: () => new Date(),
  timeZone: Intl.DateTimeFormat().resolvedOptions().timeZone,
  canRead: (host) => chrome.permissions.contains({ origins: [`https://${host}/*`] }),
}

/**
 * Chrome stops an idle service worker after about 30 seconds; a call to an extension API resets
 * that timer. A crawl can spend longer than that on Canvas requests alone, so while work runs,
 * make a cheap call every 20 seconds.
 */
async function keepAlive<T>(work: Promise<T>): Promise<T> {
  const timer = setInterval(() => void chrome.runtime.getPlatformInfo(), 20_000)
  try {
    return await work
  } finally {
    clearInterval(timer)
  }
}

/** A revoked device stops both alarms until it is paired again. */
async function afterWork(): Promise<void> {
  const saved = await store.get()
  if (saved.deviceToken === null) await stopAlarms(chrome.alarms)
}

function sync(): Promise<void> {
  return keepAlive(runSync(deps)).then(afterWork)
}

function check(): Promise<void> {
  return keepAlive(runCheck(deps)).then(afterWork)
}

async function ensureIfPaired(): Promise<void> {
  if ((await store.get()).deviceToken !== null) await ensureAlarms(chrome.alarms)
}

chrome.runtime.onInstalled.addListener(() => void ensureIfPaired())
chrome.runtime.onStartup.addListener(() => void ensureIfPaired())

chrome.alarms.onAlarm.addListener((alarm) => {
  if (alarm.name === ALARM_SYNC) void sync()
  if (alarm.name === ALARM_CHECK) void check()
})

// Opening Canvas starts one debounced full sync (never the check). Only tabs on the paired Canvas
// host are visible to this listener: the host permission is all it needs, no "tabs" permission.
chrome.tabs.onUpdated.addListener((_tabId, change, tab) => {
  if (change.status !== 'complete' || !tab.url) return
  void store.get().then((saved) => {
    if (!saved.canvasHost || !saved.deviceToken) return
    let host: string
    try {
      host = new URL(tab.url as string).host
    } catch {
      return
    }
    if (host === saved.canvasHost && shouldSyncOnCanvasOpen(saved.status, new Date())) void sync()
  })
})

// The student allowed the Canvas site (from the pair click or "Allow access"); the popup may
// have closed meanwhile, so the sync starts here.
chrome.permissions.onAdded.addListener((added) => {
  void store.get().then((saved) => {
    if (!saved.deviceToken || !saved.canvasHost) return
    if ((added.origins ?? []).includes(`https://${saved.canvasHost}/*`)) void sync()
  })
})

async function publicState(): Promise<PublicState> {
  const saved = await store.get()
  return {
    runwayBase: saved.runwayBase,
    canvasHost: saved.canvasHost,
    paired: saved.deviceToken !== null,
    status: saved.status,
  }
}

async function handle(request: Request): Promise<Reply> {
  try {
    switch (request.type) {
      case 'getState':
        break
      case 'pair':
        pairing = { canvasHost: normalizeCanvasHost(request.canvasHost), runwayBase: normalizeRunwayBase(request.runwayBase) }
        try {
          await pairDevice(deps, { ...request, platform: navigator.platform })
        } finally {
          pairing = null
        }
        await ensureAlarms(chrome.alarms)
        void sync() // the first sync; the popup follows it through storage changes
        break
      case 'sync':
        void sync()
        break
      case 'unpair':
        await unpair(store)
        await stopAlarms(chrome.alarms)
        break
    }
    return { ok: true, state: await publicState() }
  } catch (error) {
    const message = error instanceof RunwayError ? error.message : 'Something went wrong. Try again.'
    return { ok: false, message, state: await publicState() }
  }
}

chrome.runtime.onMessage.addListener((request: Request, sender, reply: (r: Reply) => void) => {
  if (sender.id !== chrome.runtime.id) return false
  void handle(request).then(reply)
  return true // the reply is async
})
