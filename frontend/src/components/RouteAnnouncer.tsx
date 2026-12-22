import { useEffect, useRef, useState } from 'react'
import { useLocation } from 'react-router-dom'

/**
 * Single-page apps don't tell screen readers that the page changed. After each navigation this
 * polite live region reads the new page's title ("Plan · Runway"). Visually hidden (A11y pass).
 */
export function RouteAnnouncer() {
  const { pathname } = useLocation()
  const [text, setText] = useState('')
  const first = useRef(true)
  useEffect(() => {
    if (first.current) {
      first.current = false
      return
    }
    // Wait a frame so the new screen has set its title.
    const t = setTimeout(() => setText(document.title), 100)
    return () => clearTimeout(t)
  }, [pathname])
  return (
    <div className="sr-only" aria-live="polite" aria-atomic="true" data-route-announcer>
      {text}
    </div>
  )
}
