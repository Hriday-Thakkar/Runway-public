import { fetchRunway } from './demo'
import type {
  DeleteRequest, Device, DevicesResponse, InviteRequest, InviteResponse, Relationship, Settings, SettingsPatch, SharingResponse, SharingScope, Supporter,
} from './contract'
import { demoFlags, wait } from './demoFlags'
import { api, ApiFailure, seg } from './api'
import { DEMO } from './mode'
import { INVITE_CODE_ALPHABET } from '@/lib/inviteCode'

// Demo stand-in for contract 3.7 (GET/PATCH /api/settings, /api/sharing, invites, revoke, export,
// delete) and the device list from 3.2. State lives in memory, the way the server will keep it.
// S5 replaces these functions with `api()` calls; screens and components do not change.

/** The demo clock: the mock-ups' "now" (Mon Nov 30, synced 12 min ago at 9:12 am). */
const DEMO_NOW = '2026-11-30T09:24'

type Store = { settings: Settings; devices: Device[]; sharing: SharingResponse; next: number }
let store: Store | null = null

async function getStore(): Promise<Store> {
  if (!store) {
    const data = await fetchRunway()
    const s = data.settings
    const flags = demoFlags()
    const supporters: Supporter[] = flags.noSupporters
      ? []
      : data.sharing.supporters.map((p, i) => ({
          id: `sp_${i + 1}`,
          name: p.name,
          initials: p.initials,
          relationship: p.relationship as Relationship,
          scopes: p.scopes as SharingScope[],
          lastViewedAt: p.lastViewedAt,
        }))
    store = {
      settings: { autonomy: s.autonomy as Settings['autonomy'], plainBackdrop: s.plainBackdrop, canvasFiles: 'syllabus', maxFileMb: 10, canvas: s.canvas, stored: s.stored, provider: s.provider },
      devices: s.devices,
      sharing: { supporters, pendingInvites: [], viewLog: flags.noSupporters ? [] : data.sharing.viewLogEvents, neverShareable: data.sharing.neverShareable },
      next: supporters.length + 1,
    }
  }
  return store
}

async function step(action: string) {
  const flags = demoFlags()
  if (flags.delayMs) await wait(flags.delayMs)
  if (flags.fail === action) throw new ApiFailure(500, 'request_failed', "That request couldn't be completed.")
}

// Same shape check the server's validator applies; the screen checks first, so this is the backstop.
const EMAIL = /^[^\s@]+@[^\s@]+\.[^\s@]+$/

/** GET /api/settings */
export async function fetchSettings(): Promise<Settings> {
  if (!DEMO) return api<Settings>('/settings')
  await step('settings')
  return (await getStore()).settings
}

/** PATCH /api/settings */
export async function patchSettings(patch: SettingsPatch): Promise<Settings> {
  if (!DEMO) return api<Settings>('/settings', { method: 'PATCH', body: patch })
  await step(patch.canvasFiles !== undefined || patch.maxFileMb !== undefined ? 'files' : 'autonomy')
  const s = await getStore()
  s.settings = { ...s.settings, ...patch }
  return s.settings
}

/** GET /api/extension/devices */
export async function fetchDevices(): Promise<DevicesResponse> {
  if (!DEMO) return api<DevicesResponse>('/extension/devices')
  await step('settings')
  return { devices: (await getStore()).devices }
}

/** DELETE /api/extension/devices/{id}: the browser stops syncing until it is paired again. */
export async function removeDevice(id: string): Promise<void> {
  if (!DEMO) return void (await api(`/extension/devices/${seg(id)}`, { method: 'DELETE' }))
  await step('device')
  const s = await getStore()
  s.devices = s.devices.filter((d) => d.id !== id)
}

/** GET /api/sharing */
export async function fetchSharing(): Promise<SharingResponse> {
  if (!DEMO) return api<SharingResponse>('/sharing')
  await step('sharing')
  return (await getStore()).sharing
}

/** Demo only: a code shaped like the server's (10 characters, no look-alikes, "XXXXX-XXXXX"). */
function newDemoCode(): string {
  const pick = () => INVITE_CODE_ALPHABET[Math.floor(Math.random() * INVITE_CODE_ALPHABET.length)]
  const half = () => Array.from({ length: 5 }, pick).join('')
  return `${half()}-${half()}`
}

/** POST /api/sharing/invites ("Create code"). The supporter shows up in the list once they accept. */
export async function sendInvite(req: InviteRequest): Promise<InviteResponse> {
  if (!DEMO) return api<InviteResponse>('/sharing/invites', { method: 'POST', body: req })
  await step('invite')
  if (req.email !== null && !EMAIL.test(req.email)) throw new ApiFailure(400, 'validation_failed', 'Enter an email address like name@example.com.', ['email'])
  const s = await getStore()
  const id = `inv_${s.next++}`
  // The invite waits in the list until the person accepts it (QA1 L4: it used to vanish after the toast).
  const expiresAt = '2026-12-07T09:24' // DEMO_NOW + 7 days
  s.sharing = { ...s.sharing, pendingInvites: [{ id, email: req.email, relationship: req.relationship, scopes: req.scopes, sentAt: DEMO_NOW, expiresAt }, ...s.sharing.pendingInvites] }
  const code = newDemoCode()
  return { invite: { id, email: req.email, relationship: req.relationship, scopes: req.scopes, code, link: `${location.origin}/join/${code}`, expiresAt } }
}

/** DELETE /api/sharing/supporters/{id}: adds "You stopped sharing with {name}" to the log. */
export async function revokeSupporter(id: string): Promise<SharingResponse> {
  if (!DEMO) return api<SharingResponse>(`/sharing/supporters/${seg(id)}`, { method: 'DELETE' })
  await step('revoke')
  const s = await getStore()
  const who = s.sharing.supporters.find((p) => p.id === id)
  if (!who) throw new ApiFailure(404, 'not_found', 'That person was not found.')
  s.sharing = {
    ...s.sharing,
    supporters: s.sharing.supporters.filter((p) => p.id !== id),
    viewLog: [{ at: DEMO_NOW, text: `You stopped sharing with ${who.name}` }, ...s.sharing.viewLog],
  }
  return s.sharing
}

/** GET /api/data/export: everything Runway stores for this student, as one JSON file. */
export async function exportData(): Promise<Blob> {
  if (!DEMO) return new Blob([JSON.stringify(await api<unknown>('/data/export'), null, 2)], { type: 'application/json' })
  await step('export')
  const data = await fetchRunway()
  const s = await getStore()
  const out = {
    exportedAt: DEMO_NOW,
    student: data.student,
    classes: data.classes,
    assessments: data.assessments,
    plan: { week: data.thisWeek, history: data.planHistory },
    settings: s.settings,
    sharing: s.sharing,
  }
  return new Blob([JSON.stringify(out, null, 2)], { type: 'application/json' })
}

/** POST /api/data/delete with { confirm: "DELETE" }. The server deletes everything and ends the session. */
export async function deleteEverything(body: DeleteRequest): Promise<void> {
  if (!DEMO) return void (await api('/data/delete', { method: 'POST', body }))
  await step('delete')
  if (body.confirm !== 'DELETE') throw new ApiFailure(400, 'validation_failed', 'Type DELETE to confirm.', ['confirm'])
  store = null
}
