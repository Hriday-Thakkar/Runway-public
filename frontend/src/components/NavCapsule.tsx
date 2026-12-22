import { Link, NavLink, useLocation } from 'react-router-dom'
import { Icon, Logo } from '@/components/icons/Icon'
import { useAppState } from '@/state/AppState'
import { useSession, type Session } from '@/data/useSession'
import { LOCAL_ONLY } from '@/data/mode'

const TABS = [
  { to: '/', label: 'Home', match: (p: string) => p === '/' },
  { to: '/plan', label: 'Plan', match: (p: string) => p.startsWith('/plan') },
  { to: '/classes', label: 'Classes', match: (p: string) => p.startsWith('/classes') },
  { to: '/study-buddy', label: 'Study Buddy', short: 'Buddy', match: (p: string) => p.startsWith('/study-buddy') },
]

export function Wordmark({ className }: { className?: string }) {
  return (
    <span className={className} style={{ display: 'inline-flex', alignItems: 'center', gap: 10, marginRight: 12 }}>
      <Logo />
      <span style={{ fontSize: 17, fontWeight: 700, letterSpacing: '-.3px' }}>Runway</span>
    </span>
  )
}

/** `setup`: the Connect screen's capsule (DESIGN §6, 01 Connect): wordmark and "Setting up for …", no tabs. */
export function NavCapsule({ variant = 'main' }: { variant?: 'main' | 'setup' }) {
  const student = useSession()
  if (variant === 'setup') {
    return (
      <nav aria-label="Setup" className="glass nav-capsule">
        <Wordmark />
        <span style={{ flex: 1 }} />
        <span className="meta" style={{ marginRight: 12 }}>Setting up for {student.name}</span>
      </nav>
    )
  }
  return <MainNav student={student} />
}

function MainNav({ student }: { student: Session }) {
  const { pathname } = useLocation()
  const { needsYouCount } = useAppState()
  const onSettings = pathname.startsWith('/settings')
  const onNotifications = pathname.startsWith('/notifications')
  return (
    <nav aria-label="Main" className="glass nav-capsule nav-main">
      <Wordmark className="nav-wordmark" />
      {TABS.map((t) => (
        <NavLink key={t.to} to={t.to} className="tab" aria-label={'short' in t ? t.label : undefined} aria-current={t.match(pathname) ? 'page' : undefined}>
          {'short' in t ? (
            <>
              <span className="tab-long">{t.label}</span>
              <span className="tab-short">{t.short}</span>
            </>
          ) : (
            t.label
          )}
        </NavLink>
      ))}
      <span className="nav-spacer" style={{ flex: 1 }} />
      {/* While the student pages run on demo data (QA1 C3), say so once, like the admin "Example numbers" badge. */}
      {LOCAL_ONLY && <span className="badge badge--neutral nav-sync" title="Changes last until you reload, and other pages don't follow them yet.">Demo · resets on reload</span>}
      <SyncStatus sync={student.sync} />
      <Link
        to="/notifications"
        className="iconbtn"
        aria-label={needsYouCount > 0 ? `Notifications, ${needsYouCount} need you` : 'Notifications'}
        aria-current={onNotifications ? 'page' : undefined}
        style={onNotifications ? { background: 'var(--ink-deep)', color: '#fff', borderColor: 'var(--ink-deep)' } : undefined}
      >
        <Icon name="bell" />
        {needsYouCount > 0 && (
          <span
            className="num"
            style={{
              position: 'absolute', top: -2, right: -2, minWidth: 20, height: 20, padding: '0 5px', boxSizing: 'border-box',
              borderRadius: 100, background: 'var(--warn)', color: '#fff', fontSize: 12, fontWeight: 700,
              display: 'inline-flex', alignItems: 'center', justifyContent: 'center', border: '2px solid #fff',
            }}
          >
            {needsYouCount}
          </span>
        )}
      </Link>
      <Link
        to="/settings"
        aria-label={`Settings, ${student.name}, ${student.initials}`}
        style={{
          width: 44, height: 44, borderRadius: '50%', display: 'inline-flex', alignItems: 'center', justifyContent: 'center',
          fontSize: 14, fontWeight: 700,
          background: onSettings ? 'var(--ink-deep)' : 'var(--hairline-soft)',
          color: onSettings ? '#fff' : 'var(--ink-deep)',
        }}
      >
        {student.initials}
      </Link>
    </nav>
  )
}

/** Sync status (INTERACTIONS "Global"): check + "Synced 12 min ago", "Syncing…", or a link when the student must act. */
function SyncStatus({ sync }: { sync: Session['sync'] }) {
  const box: React.CSSProperties = { display: 'inline-flex', alignItems: 'center', gap: 6, fontSize: 14, color: 'var(--steel)', marginRight: 4 }
  if (sync.state === 'canvas_session_expired' || sync.state === 'extension_missing') {
    return (
      <Link to="/connect" className="nav-sync textlink" style={{ ...box, fontWeight: 700, color: sync.state === 'canvas_session_expired' ? 'var(--warn-text)' : 'var(--primary)' }}>
        {sync.label}
      </Link>
    )
  }
  return (
    <span className="nav-sync" style={box} aria-live="polite">
      <span style={{ color: sync.state === 'syncing' ? 'var(--steel)' : 'var(--success)', display: 'inline-flex' }}>
        <Icon name={sync.state === 'syncing' ? 'sync' : 'check'} />
      </span>
      {sync.label}
    </span>
  )
}
