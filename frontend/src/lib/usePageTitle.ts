import { useEffect } from 'react'

/** Sets the tab title to "{title} · Runway" so each page has its own name (WCAG 2.4.2). The route announcer reads it. */
export function usePageTitle(title: string | null) {
  useEffect(() => {
    document.title = title ? `${title} · Runway` : 'Runway'
  }, [title])
}
