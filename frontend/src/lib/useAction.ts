import { useCallback, useRef, useState } from 'react'

/**
 * Runs an async action with the shared lock-and-label behaviour from INTERACTIONS.md:
 * busy while running, further presses ignored, `error` set if it throws.
 * The demo actions resolve after a short delay; real mutations plug in here.
 */
export function useAction(run: () => Promise<void> | void, delayMs = 350) {
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState(false)
  const lock = useRef(false)
  const fire = useCallback(async () => {
    if (lock.current) return
    lock.current = true
    setBusy(true)
    setError(false)
    try {
      await new Promise((r) => setTimeout(r, delayMs))
      await run()
    } catch {
      setError(true)
    } finally {
      lock.current = false
      setBusy(false)
    }
  }, [run, delayMs])
  return { busy, error, fire }
}
