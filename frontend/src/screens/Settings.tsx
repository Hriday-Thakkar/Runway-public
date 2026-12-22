import { useCallback, useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { PageShell } from '@/components/PageShell'
import { AccountCard } from '@/components/AccountCard'
import { AutonomyCard } from '@/components/settings/AutonomyCard'
import { CanvasFilesCard } from '@/components/settings/CanvasFilesCard'
import { ConnectionsCard } from '@/components/settings/ConnectionsCard'
import { InviteCard } from '@/components/settings/InviteCard'
import { StoredDataCard } from '@/components/settings/StoredDataCard'
import { SupportersCard } from '@/components/settings/SupportersCard'
import { Button } from '@/components/ui/Button'
import { Toast } from '@/components/ui/Toast'
import { useSettings, useSharing } from '@/data/useSettings'
import { usePageTitle } from '@/lib/usePageTitle'
import { useSession } from '@/data/useSession'

const SECTIONS = [
  { id: 'connections', label: 'Connections' },
  { id: 'autonomy', label: 'Autonomy' },
  { id: 'sharing', label: 'Sharing' },
  { id: 'privacy', label: 'Privacy and data' },
] as const
type Section = (typeof SECTIONS)[number]['id']

/** 07 Settings: sub-nav (Connections, Autonomy, Sharing, Privacy and data) and one section at a time. */
export function Settings() {
  const { today } = useSession()
  const { section: param } = useParams()
  const section: Section = SECTIONS.some((s) => s.id === param) ? (param as Section) : 'sharing'
  const title = SECTIONS.find((s) => s.id === section)!.label
  const [toast, setToast] = useState<string | null>(null)
  const clearToast = useCallback(() => setToast(null), [])

  usePageTitle(`Settings · ${title}`)
  return (
    <PageShell>
      <div className="stack-sm" style={{ display: 'grid', gridTemplateColumns: '220px minmax(0,1fr)', gap: 24, alignItems: 'start', paddingTop: 12 }}>
        <nav aria-label="Settings" style={{ display: 'flex', flexDirection: 'column', gap: 4, paddingTop: 56 }}>
          {SECTIONS.map((s) => (
            <Link key={s.id} to={`/settings/${s.id}`} className="tab" aria-current={s.id === section ? 'page' : undefined} style={{ justifyContent: 'flex-start' }}>
              {s.label}
            </Link>
          ))}
        </nav>
        <div style={{ display: 'flex', flexDirection: 'column', gap: 20, minWidth: 0 }}>
          <div style={{ padding: '0 8px' }}>
            <h1 className="h1">{title}</h1>
            {/* Settings opens on Sharing (F7 decision) and Sharing also shows what Runway stores, as in the 07
                mock-up; one line says both (QA1 L11). */}
            {section === 'sharing' && <p className="meta" style={{ margin: '4px 0 0' }}>Settings opens here: who can see your summary, and what Runway stores about you.</p>}
          </div>
          {section === 'connections' && <ConnectionsSection today={today} />}
          {section === 'autonomy' && <AutonomySection />}
          {section === 'sharing' && <SharingSection today={today} onToast={setToast} />}
          {section === 'privacy' && <PrivacySection />}
        </div>
      </div>
      <Toast message={toast} onDone={clearToast} align="start" />
    </PageShell>
  )
}

function ConnectionsSection({ today }: { today: string }) {
  const settings = useSettings()
  return (
    <>
      <Loaded q={settings} label="your connections">{(s) => <ConnectionsCard settings={s} today={today} />}</Loaded>
      {settings.data && <CanvasFilesCard settings={settings.data} />}
      <AccountCard />
    </>
  )
}

function AutonomySection() {
  return <Loaded q={useSettings()} label="your settings">{(s) => <AutonomyCard settings={s} />}</Loaded>
}

/** As drawn in the 07 mock-up: invite, people and view log, then what Runway stores. */
function SharingSection({ today, onToast }: { today: string; onToast: (m: string) => void }) {
  const sharing = useSharing()
  const settings = useSettings()
  return (
    <>
      <Loaded q={sharing} label="sharing">
        {(s) => (
          <>
            <InviteCard neverShareable={s.neverShareable} onToast={onToast} />
            <SupportersCard sharing={s} today={today} />
          </>
        )}
      </Loaded>
      <Loaded q={settings} label="what Runway stores">{(s) => <StoredDataCard settings={s} />}</Loaded>
    </>
  )
}

function PrivacySection() {
  return <Loaded q={useSettings()} label="what Runway stores">{(s) => <StoredDataCard settings={s} />}</Loaded>
}

/** Loading skeleton, inline error with Try again, or the content. */
function Loaded<T>({ q, label, children }: { q: { data: T | undefined; isLoading: boolean; isError: boolean; refetch: () => unknown }; label: string; children: (d: T) => React.ReactNode }) {
  if (q.isLoading) {
    return (
      <div role="status" aria-label={`Loading ${label}`} aria-busy="true" className="glass" style={{ padding: 28, display: 'flex', flexDirection: 'column', gap: 12 }}>
        <div className="skeleton" style={{ height: 26, width: '40%' }} />
        <div className="skeleton" style={{ height: 18, width: '70%' }} />
        <div className="skeleton" style={{ height: 44 }} />
      </div>
    )
  }
  if (q.isError || q.data === undefined) {
    return (
      <div className="glass" style={{ padding: 24, display: 'flex', alignItems: 'center', gap: 12, flexWrap: 'wrap' }}>
        <p role="alert" style={{ margin: 0, fontSize: 14, color: 'var(--warn-text)' }}>Couldn't load {label}. Try again.</p>
        <Button sm onClick={() => void q.refetch()}>Try again</Button>
      </div>
    )
  }
  return <>{children(q.data)}</>
}
