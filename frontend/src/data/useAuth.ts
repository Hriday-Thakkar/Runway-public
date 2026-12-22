import { useQuery, useQueryClient } from '@tanstack/react-query'
import { acceptInvite, fetchMe, login, logout, register } from './auth'
import type { AcceptInviteRequest } from './contract'
import { DEMO } from './mode'

/** `data` is the signed-in user (`Me`), `null` when signed out, `undefined` while loading. */
export function useMe() {
  // Real mode re-reads it every minute so the nav's sync line ("Synced 4 min ago", "Syncing…") stays current.
  return useQuery({ queryKey: ['me'], queryFn: fetchMe, retry: false, staleTime: 60_000, refetchInterval: DEMO ? false : 60_000 })
}

/** Sign in, create an account (then sign in), sign out. Each refreshes `useMe`. */
/** "signedOut" right after signing out, "deleted" right after deleting everything, else undefined. */
export function useAuthNote(): string | undefined {
  return useQueryClient().getQueryData<string>(['authNote'])
}

export function useAuthActions() {
  const qc = useQueryClient()
  const refreshMe = async () => {
    qc.setQueryData(['me'], await fetchMe())
  }
  return {
    signIn: async (email: string, password: string) => {
      await login(email, password)
      qc.removeQueries({ queryKey: ['authNote'] })
      await refreshMe()
    },
    signUp: async (name: string, email: string, password: string) => {
      await register(name, email, password)
      await login(email, password)
      await refreshMe()
    },
    /** Accept a student's invite code; afterwards the person is a signed-in supporter. */
    joinWithCode: async (code: string, account: AcceptInviteRequest | null) => {
      const res = await acceptInvite(code, account)
      qc.removeQueries({ queryKey: ['authNote'] })
      qc.removeQueries({ queryKey: ['supporter'] })
      await refreshMe()
      return res
    },
    /** `note` tells Login what to say: "signedOut" or, after Delete everything, "deleted". */
    signOut: async (note: 'signedOut' | 'deleted' = 'signedOut') => {
      try {
        await logout()
      } catch (e) {
        // After a delete the server has already ended the session; anything else is a real failure.
        if (note !== 'deleted') throw e
      }
      // Drop everything that belonged to the old session; the demo JSON stays.
      qc.removeQueries({ predicate: (q) => q.queryKey[0] !== 'runway' && q.queryKey[0] !== 'me' })
      // Read by Login ("You're signed out."); the guard then sends every page to /login.
      qc.setQueryData(['authNote'], note)
      qc.setQueryData(['me'], null)
    },
  }
}
