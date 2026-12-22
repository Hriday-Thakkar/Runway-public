import { Link, useSearchParams } from 'react-router-dom'

/**
 * Day by day (the week grid, 04) / At a glance (04b): two pages, so links in a segmented capsule. The week
 * picked with the week arrows (`?week=`) carries over, so switching layout keeps the same week.
 */
export function PlanViewSwitch({ current }: { current: 'day' | 'glance' }) {
  const [params] = useSearchParams()
  const week = params.get('week')
  const q = week && /^\d{4}-\d{2}-\d{2}$/.test(week) ? `?week=${week}` : ''
  return (
    <nav aria-label="Plan layout" className="glass" style={{ display: 'inline-flex', padding: 4, borderRadius: 100, gap: 2 }}>
      <Link to={`/plan${q}`} className="tab" aria-current={current === 'day' ? 'page' : undefined}>Day by day</Link>
      <Link to={`/plan/glance${q}`} className="tab" aria-current={current === 'glance' ? 'page' : undefined}>At a glance</Link>
    </nav>
  )
}
