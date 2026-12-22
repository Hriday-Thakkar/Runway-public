import { fetchRunway } from './demo'
import type { AdminRunsResponse, AdminStats, AdminTrace, EvalsResponse, HeldItem, HeldResponse, UsageResponse } from './contract'
import { demoFlags, wait } from './demoFlags'
import { api, ApiFailure, seg } from './api'
import { DEMO } from './mode'

// Demo stand-in for contract 3.9. Stats, runs, held items and usage are example numbers
// (`example: true`); the evaluation is copied from the real run in eval/results.json.
// S5 replaces these functions with `api()` calls.

async function step(action: string) {
  const flags = demoFlags()
  if (flags.delayMs) await wait(flags.delayMs)
  if (flags.fail === action) throw new ApiFailure(500, 'request_failed', "That request couldn't be completed.")
}

let held: HeldItem[] | null = null
async function heldStore(): Promise<HeldItem[]> {
  if (!held) held = demoFlags().noHeld ? [] : (await fetchRunway()).admin.held.map((h) => ({ ...h }))
  return held
}

/** GET /api/admin/stats. The held count follows the held list. */
export async function fetchStats(): Promise<AdminStats> {
  if (!DEMO) return api<AdminStats>('/admin/stats')
  await step('stats')
  const a = (await fetchRunway()).admin
  const items = await heldStore()
  return { example: true, ...a.stats, held: items.length, heldNewSince: a.stats.heldNewSince }
}

/** GET /api/admin/runs */
export async function fetchRuns(): Promise<AdminRunsResponse> {
  if (!DEMO) return api<AdminRunsResponse>('/admin/runs')
  await step('runs')
  const runs = (await fetchRunway()).admin.runs.map(({ trace: _trace, ...r }) => r)
  return { runs, nextCursor: null }
}

/** GET /api/admin/runs/{id} */
export async function fetchTrace(id: string): Promise<AdminTrace> {
  if (!DEMO) return api<AdminTrace>(`/admin/runs/${seg(id)}`)
  await step('trace')
  const run = (await fetchRunway()).admin.runs.find((r) => r.id === id)
  if (!run) throw new ApiFailure(404, 'not_found', 'That run was not found.')
  return { id, steps: run.trace }
}

/** GET /api/admin/held */
export async function fetchHeld(): Promise<HeldResponse> {
  if (!DEMO) return api<HeldResponse>('/admin/held')
  await step('held')
  return { items: [...(await heldStore())] }
}

/** POST /api/admin/held/{id}/release (applies the extraction and logs who released it) or …/discard. */
export async function decideHeld(id: string, action: 'release' | 'discard'): Promise<void> {
  if (!DEMO) return void (await api(`/admin/held/${seg(id)}/${action}`, { method: 'POST' }))
  await step(action)
  const items = await heldStore()
  if (!items.some((h) => h.id === id)) throw new ApiFailure(404, 'not_found', 'That item was already handled.')
  held = items.filter((h) => h.id !== id)
}

/** GET /api/admin/usage */
export async function fetchUsage(): Promise<UsageResponse> {
  if (!DEMO) return api<UsageResponse>('/admin/usage')
  await step('usage')
  return { example: true, days: (await fetchRunway()).admin.usage }
}

/** GET /api/admin/evals */
export async function fetchEvals(): Promise<EvalsResponse> {
  if (!DEMO) return api<EvalsResponse>('/admin/evals')
  await step('evals')
  return (await fetchRunway()).admin.evalRun
}
