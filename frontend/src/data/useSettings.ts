import { useCallback } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import type { InviteRequest, SettingsPatch } from './contract'
import { deleteEverything, exportData, fetchDevices, fetchSettings, fetchSharing, patchSettings, removeDevice, revokeSupporter, sendInvite } from './settings'

const RETRY = { retry: 1, retryDelay: 300 } as const
const KEYS = { settings: ['settings'], devices: ['settings', 'devices'], sharing: ['sharing'] } as const

/** GET /api/settings (contract `Settings`). */
export function useSettings() {
  return useQuery({ queryKey: KEYS.settings, queryFn: fetchSettings, staleTime: Infinity, ...RETRY })
}

/** GET /api/extension/devices. */
export function useDevices() {
  return useQuery({ queryKey: KEYS.devices, queryFn: fetchDevices, staleTime: Infinity, ...RETRY })
}

/** GET /api/sharing (contract `SharingResponse`). */
export function useSharing() {
  return useQuery({ queryKey: KEYS.sharing, queryFn: fetchSharing, staleTime: Infinity, ...RETRY })
}

/** Settings writes. Each throws on failure (for `useAction`); on success the matching query updates. */
export function useSettingsActions() {
  const qc = useQueryClient()
  const setAutonomy = useCallback(async (patch: SettingsPatch) => {
    qc.setQueryData(KEYS.settings, await patchSettings(patch))
  }, [qc])
  const forgetDevice = useCallback(async (id: string) => {
    await removeDevice(id)
    await qc.invalidateQueries({ queryKey: KEYS.devices })
  }, [qc])
  const invite = useCallback(async (req: InviteRequest) => {
    const res = await sendInvite(req)
    await qc.invalidateQueries({ queryKey: KEYS.sharing })
    return res
  }, [qc])
  const revoke = useCallback(async (id: string) => {
    qc.setQueryData(KEYS.sharing, await revokeSupporter(id))
  }, [qc])
  const download = useCallback(() => exportData(), [])
  const deleteAll = useCallback(() => deleteEverything({ confirm: 'DELETE' }), [])
  // Any part of PATCH /api/settings; `setAutonomy` is the older name for the same call.
  return { setAutonomy, saveSettings: setAutonomy, forgetDevice, invite, revoke, download, deleteAll }
}
