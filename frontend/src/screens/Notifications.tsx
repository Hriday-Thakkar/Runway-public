import { useEffect, useRef, useState } from 'react'
import { PageShell } from '@/components/PageShell'
import { ChangeCard } from '@/components/ChangeCard'
import { UpdatesList } from '@/components/UpdatesList'
import { Button } from '@/components/ui/Button'
import { SegmentedList, TabCount, TabPanel, TabsRoot } from '@/components/ui/Tabs'
import { useDecisions, useNotifications } from '@/data/useNotifications'
import { usePageTitle } from '@/lib/usePageTitle'
import { useSession } from '@/data/useSession'

// Pending "mark read" from the last time the page was left. A remount right away (React StrictMode in
// dev) cancels it, so only a real departure moves resolved items to Updates.
let pendingRead: ReturnType<typeof setTimeout> | undefined

const FOOTER = 'Missed blocks never pile up here. Runway quietly moves or drops them and notes it in your plan.'

export function Notifications() {
  const { today } = useSession()
  usePageTitle('Notifications')
  const { data: n, isLoading, isError, refetch } = useNotifications()
  const { read } = useDecisions()
  const [tab, setTab] = useState<string | null>(null)

  // Default tab: Needs you if it has items, else Updates (INTERACTIONS 05). Chosen once, when data arrives.
  const current = tab ?? (n ? (n.needsYou.items.length > 0 ? 'needs-you' : 'updates') : 'needs-you')

  // Resolved items move from Needs you to Updates after the student leaves the page (INTERACTIONS 05).
  const resolved = useRef<string[]>([])
  useEffect(() => {
    resolved.current = n ? n.needsYou.items.filter((c) => !n.unresolvedIds.includes(c.id)).map((c) => c.id) : []
  }, [n])
  useEffect(() => {
    clearTimeout(pendingRead)
    return () => {
      const ids = resolved.current
      pendingRead = setTimeout(() => void read(ids), 0)
    }
  }, [read])

  return (
    <PageShell maxWidth={1040}>
      <TabsRoot value={current} onValueChange={setTab}>
        <header style={{ display: 'flex', flexWrap: 'wrap', alignItems: 'flex-end', justifyContent: 'space-between', gap: 16, padding: '12px 8px 0' }}>
          <h1 className="h1" style={{ margin: 0, fontSize: 36, lineHeight: 1.2, fontWeight: 600, letterSpacing: '-.7px', color: 'var(--ink-deep)' }}>
            Notifications
          </h1>
          <SegmentedList
            label="Notification type"
            items={[
              { value: 'needs-you', label: 'Needs you', badge: n ? <TabCount n={n.needsYou.counts.needsYou} warn /> : null },
              { value: 'updates', label: 'Updates', badge: n ? <TabCount n={n.updates.items.length} /> : null },
            ]}
          />
        </header>

        {/* Both panels always exist so each tab's aria-controls points at something, even while loading (A11y pass). */}
        {(['needs-you', 'updates'] as const).map((tab) => (
          <TabPanel key={tab} value={tab}>
            {isLoading ? (
              <CardSkeletons />
            ) : isError || !n ? (
              <div className="glass" style={{ padding: 24, display: 'flex', alignItems: 'center', gap: 12, flexWrap: 'wrap' }}>
                <p role="alert" style={{ margin: 0, fontSize: 14, color: 'var(--warn-text)' }}>Couldn't load your notifications. Try again.</p>
                <Button sm onClick={() => void refetch()}>Try again</Button>
              </div>
            ) : tab === 'needs-you' ? (
              n.needsYou.items.length === 0 ? <CaughtUp /> : n.needsYou.items.map((c) => <ChangeCard key={c.id} card={c} today={today} />)
            ) : n.updates.items.length === 0 ? (
              <CaughtUp />
            ) : (
              <UpdatesList cards={n.updates.items} today={today} />
            )}
          </TabPanel>
        ))}
      </TabsRoot>
      <p style={{ margin: 0, padding: '0 8px', fontSize: 14, color: 'var(--steel)' }}>{FOOTER}</p>
    </PageShell>
  )
}

function CaughtUp() {
  return (
    <div className="glass" style={{ padding: '40px 28px', textAlign: 'center' }}>
      <p className="meta" style={{ margin: 0 }}>You're all caught up.</p>
    </div>
  )
}

/** Loading: card-shaped skeleton bars, no spinner (INTERACTIONS: empty, loading and error states). */
function CardSkeletons() {
  return (
    <div aria-busy="true" aria-label="Loading notifications" role="status" style={{ display: 'flex', flexDirection: 'column', gap: 16 }}>
      {[0, 1].map((i) => (
        <div key={i} className="glass" style={{ padding: '26px 28px', display: 'flex', flexDirection: 'column', gap: 14 }}>
          <div className="skeleton" style={{ height: 26, width: '55%' }} />
          <div className="skeleton" style={{ height: 76 }} />
          <div className="skeleton" style={{ height: 18, width: '70%' }} />
          <div style={{ display: 'flex', gap: 8 }}>
            <div className="skeleton" style={{ height: 44, width: 132, borderRadius: 100 }} />
            <div className="skeleton" style={{ height: 44, width: 160, borderRadius: 100 }} />
          </div>
        </div>
      ))}
    </div>
  )
}
