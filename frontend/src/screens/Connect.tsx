import { useEffect, useState, type CSSProperties, type ReactNode } from 'react'
import { PageShell } from '@/components/PageShell'
import { CanvasFilesSetup } from '@/components/settings/CanvasFilesCard'
import { Icon } from '@/components/icons/Icon'
import { Button, LinkButton } from '@/components/ui/Button'
import type { PairCodeResponse, SyncProgress } from '@/data/contract'
import { useConnectStatus, usePairCode, useSyncProgress } from '@/data/useConnect'
import { clock } from '@/lib/format'
import { canvasHost, currentLine, percent, splitLine } from '@/lib/syncLog'
import { useAction } from '@/lib/useAction'
import { usePageTitle } from '@/lib/usePageTitle'

// 01 Connect (DESIGN §6, INTERACTIONS "01 Connect"). Three steps: Install, Pair, First sync.
// Before a device is paired the left card shows the pairing code; after, the live first-sync log.

type Phase = 'install' | 'pair' | 'sync'
type StepState = 'done' | 'current' | 'todo'

const DIVIDER = '1px solid rgba(10,19,23,.06)'

export function Connect() {
  usePageTitle('Connect Canvas')
  const [code, setCode] = useState<PairCodeResponse | null>(null)
  const status = useConnectStatus()
  const syncId = status.data?.syncId ?? null
  const progress = useSyncProgress(syncId)

  const hasDevice = (status.data?.devices.length ?? 0) > 0

  const phase: Phase = hasDevice ? 'sync' : code ? 'pair' : 'install'
  const p = progress.data
  const stepNo = phase === 'install' ? 1 : phase === 'pair' ? 2 : 3
  const host = p ? canvasHost(p.lines) : null

  return (
    <PageShell maxWidth={1120} nav="setup">
      <div style={{ display: 'flex', flexDirection: 'column', gap: 8, padding: '24px 8px 0', maxWidth: 720 }}>
        <span style={{ fontSize: 14, fontWeight: 700, color: 'var(--steel)' }}>Step {stepNo} of 3</span>
        <h1 style={{ margin: 0, fontSize: 40, lineHeight: 1.15, fontWeight: 600, letterSpacing: '-.8px', color: 'var(--ink-deep)' }}>Connect Canvas</h1>
        <p style={{ margin: 0, fontSize: 18, color: 'var(--charcoal)' }}>Runway reads your courses through a small Chrome extension. It takes about a minute.</p>
      </div>

      <ol aria-label="Setup steps" style={{ margin: 0, padding: 0, listStyle: 'none', display: 'grid', gridTemplateColumns: 'repeat(3,minmax(0,1fr))', gap: 12 }}>
        <Step n={1} title="Install" state={phase === 'install' ? 'current' : 'done'} sub={phase === 'install' ? 'Add Runway for Chrome' : 'Runway for Chrome added'} />
        <Step
          n={2}
          title="Pair"
          state={phase === 'sync' ? 'done' : phase === 'pair' ? 'current' : 'todo'}
          sub={phase === 'sync' ? `Paired with ${host ?? status.data?.devices[0]?.name ?? 'your browser'}` : phase === 'pair' ? 'Type the code in the extension' : 'Link it to your account'}
        />
        <Step
          n={3}
          title="First sync"
          state={phase !== 'sync' ? 'todo' : p?.done && !p.failed ? 'done' : 'current'}
          sub={phase !== 'sync' ? 'Reads your classes' : p?.failed ? 'Will retry' : p?.done ? 'Done' : 'In progress'}
        />
      </ol>

      <div style={{ display: 'grid', gridTemplateColumns: 'minmax(0,1.5fr) minmax(300px,1fr)', gap: 20, alignItems: 'start' }}>
        {phase === 'sync' ? (
          <SyncCard progress={p} loading={progress.isLoading || (!syncId && !status.isError)} error={progress.isError} retry={() => progress.refetch()} />
        ) : (
          <PairCard code={code} onCode={setCode} statusError={status.isError} retryStatus={() => status.refetch()} />
        )}
        <div style={{ display: 'flex', flexDirection: 'column', gap: 20 }}>
          <TrustBox />
          <CanvasFilesSetup />
        </div>
      </div>
    </PageShell>
  )
}

function Step({ n, title, sub, state }: { n: number; title: string; sub: string; state: StepState }) {
  const circle: CSSProperties = { width: 32, height: 32, borderRadius: '50%', boxSizing: 'border-box', display: 'inline-flex', alignItems: 'center', justifyContent: 'center', flex: 'none', fontWeight: 700 }
  return (
    <li
      className="glass"
      aria-current={state === 'current' ? 'step' : undefined}
      style={{ padding: '18px 20px', display: 'flex', gap: 14, alignItems: 'center', borderRadius: 20, outline: state === 'current' ? '2px solid var(--ink-deep)' : undefined }}
    >
      {state === 'done' ? (
        <span style={{ ...circle, background: 'var(--ink-deep)', color: '#fff' }}>
          <Icon name="check" />
        </span>
      ) : (
        <span
          className="num"
          aria-hidden="true"
          style={{ ...circle, background: '#fff', border: `2px solid ${state === 'current' ? 'var(--ink-deep)' : 'var(--hairline)'}`, color: state === 'current' ? 'var(--ink-deep)' : 'var(--steel)' }}
        >
          {n}
        </span>
      )}
      <span style={{ display: 'flex', flexDirection: 'column', lineHeight: 1.3 }}>
        <span style={{ fontSize: 16, fontWeight: 600, color: 'var(--ink-deep)' }}>
          {title}
          <span className="sr-only">{state === 'done' ? ', done' : state === 'current' ? ', current step' : ', not started'}</span>
        </span>
        <span className="meta">{sub}</span>
      </span>
    </li>
  )
}

function Card({ id, title, children }: { id: string; title: string; children: ReactNode }) {
  return (
    <section aria-labelledby={id} className="glass" style={{ padding: 28, display: 'flex', flexDirection: 'column', gap: 20 }}>
      <h2 id={id} className="h2">{title}</h2>
      {children}
    </section>
  )
}

function ErrorLine({ text, retry }: { text: string; retry: () => void }) {
  return (
    <div style={{ display: 'flex', gap: 10, alignItems: 'center', flexWrap: 'wrap' }}>
      <span role="status" style={{ fontSize: 14, color: 'var(--warn-text)' }}>{text}</span>
      <Button sm onClick={retry}>Try again</Button>
    </div>
  )
}

function PairCard({ code, onCode, statusError, retryStatus }: { code: PairCodeResponse | null; onCode: (c: PairCodeResponse) => void; statusError: boolean; retryStatus: () => void }) {
  const create = usePairCode()
  const get = useAction(async () => onCode(await create()))
  const [now, setNow] = useState(() => Date.now())
  useEffect(() => {
    if (!code) return
    const t = setInterval(() => setNow(Date.now()), 1000)
    return () => clearInterval(t)
  }, [code])
  const expires = code ? new Date(code.expiresAt) : null
  const expired = expires !== null && now >= expires.getTime()

  if (!code) {
    return (
      <Card id="h-pair" title="Pair your browser">
        <p style={{ margin: '-16px 0 0', fontSize: 15, color: 'var(--charcoal)' }}>
          Add Runway for Chrome, then open it and choose Pair. It asks for a code from this page.
        </p>
        <div style={{ display: 'flex', gap: 10, flexWrap: 'wrap', alignItems: 'center' }}>
          <Button variant="ink" busy={get.busy} busyLabel="Getting a code…" onClick={get.fire}>Get a pairing code</Button>
        </div>
        {get.error && <ErrorLine text="Couldn't get a code. Nothing changed. Try again." retry={get.fire} />}
      </Card>
    )
  }
  return (
    <Card id="h-pair" title="Type this code in the extension">
      <div className="well" style={{ padding: '18px 22px', display: 'flex', flexDirection: 'column', gap: 4 }}>
        <span className="num" style={{ fontSize: 36, lineHeight: 1.2, fontWeight: 600, letterSpacing: '.08em', color: expired ? 'var(--stone)' : 'var(--ink-deep)', textDecoration: expired ? 'line-through' : undefined }}>
          {code.code}
        </span>
        <span className="meta">{expired ? 'This code expired.' : `Works once, until ${clock(expires as Date)}.`}</span>
      </div>
      <p aria-live="polite" style={{ margin: 0, fontSize: 15, color: 'var(--charcoal)' }}>
        {expired ? 'Get a new code to pair.' : 'Waiting for the extension… This page moves on by itself once it pairs.'}
      </p>
      {statusError && <ErrorLine text="Couldn't check for the extension. Try again." retry={retryStatus} />}
      {get.error && <ErrorLine text="Couldn't get a new code. The old one still works. Try again." retry={get.fire} />}
      <div style={{ display: 'flex', gap: 10, flexWrap: 'wrap', alignItems: 'center' }}>
        <Button variant={expired ? 'ink' : 'ghost'} busy={get.busy} busyLabel="Getting a code…" onClick={get.fire}>Get a new code</Button>
      </div>
    </Card>
  )
}

function SyncCard({ progress, loading, error, retry }: { progress: SyncProgress | undefined; loading: boolean; error: boolean; retry: () => void }) {
  const finished = progress?.done ?? false
  const pct = progress ? percent(progress.progress) : 0
  const current = progress ? currentLine(progress.lines) : -1
  return (
    <section aria-labelledby="h-sync" className="glass" style={{ padding: 28, display: 'flex', flexDirection: 'column', gap: 20 }}>
      <div style={{ display: 'flex', flexDirection: 'column', gap: 4 }}>
        <h2 id="h-sync" className="h2">{progress?.headline ?? 'Reading your classes…'}</h2>
        <p style={{ margin: 0, fontSize: 15, color: 'var(--charcoal)' }}>
          {progress?.failed
            ? 'Your classes stay as they were. Runway tries again on the next sync.'
            : finished
              ? 'Your classes and your first plan are on Home.'
              : "You can leave this page. Runway keeps going and will tell you when it's done."}
        </p>
      </div>
      <div
        role="progressbar"
        aria-label="First sync progress"
        aria-valuemin={0}
        aria-valuemax={100}
        aria-valuenow={pct}
        style={{ height: 8, borderRadius: 100, background: 'rgba(10,19,23,.08)', overflow: 'hidden' }}
      >
        <div style={{ height: '100%', borderRadius: 100, background: 'var(--ink-deep)', transition: 'width 400ms ease', width: `${pct}%` }} />
      </div>
      {loading && !progress ? (
        <div aria-hidden="true" style={{ display: 'flex', flexDirection: 'column', gap: 18, padding: '10px 0' }}>
          {[70, 55, 80].map((w) => <div key={w} className="skeleton" style={{ height: 18, width: `${w}%` }} />)}
        </div>
      ) : (
        <ul aria-label="First sync log" aria-live="polite" style={{ margin: 0, padding: 0, listStyle: 'none', display: 'flex', flexDirection: 'column', gap: 2 }}>
          {progress?.lines.map((l, i) => {
            const { label, count } = splitLine(l.text)
            const isCurrent = i === current
            return (
              <li key={i} style={{ display: 'flex', gap: 12, alignItems: 'center', padding: '10px 0', borderBottom: DIVIDER, fontSize: 15 }}>
                <span
                  aria-hidden="true"
                  style={{
                    width: 22, height: 22, borderRadius: '50%', display: 'inline-flex', alignItems: 'center', justifyContent: 'center', flex: 'none', boxSizing: 'border-box',
                    ...(l.done ? { background: 'var(--ink-deep)', color: '#fff' } : { background: '#fff', border: `2px solid ${isCurrent ? 'var(--primary)' : 'var(--hairline)'}`, color: 'transparent' }),
                  }}
                >
                  <Icon name="check" />
                </span>
                <span style={isCurrent ? { color: 'var(--ink-deep)', fontWeight: 600 } : { color: 'var(--ink)' }}>
                  {label}
                  <span className="sr-only">{l.done ? ', done' : ', in progress'}</span>
                </span>
                <span style={{ flex: 1 }} />
                {count && <span className="num meta">{count}</span>}
              </li>
            )
          })}
        </ul>
      )}
      {error && <ErrorLine text="Couldn't check progress. Runway is still reading your classes. Try again." retry={retry} />}
      {/* No calendar step: calendar connect (B6) was cut, so a "Next" line here would lead nowhere (QA M8). */}
      <div style={{ display: 'flex', gap: 10, flexWrap: 'wrap', alignItems: 'center' }}>
        {finished ? (
          <LinkButton to="/" variant="ink">Go to Home</LinkButton>
        ) : (
          <Button disabled>Go to Home</Button>
        )}
      </div>
    </section>
  )
}

const CAN = ['Reads your courses, grades and announcements']
const CANNOT = [
  'Never sees your password. You stay signed in to Canvas in your own browser.',
  'Never submits, posts or messages anyone',
  'Never acts on instructions found inside course text',
]

function TrustBox() {
  const item = (text: string, can: boolean) => (
    <li key={text} style={{ display: 'flex', gap: 10, alignItems: 'flex-start' }}>
      <span style={{ color: can ? 'var(--success-text)' : 'var(--steel)', display: 'inline-flex', marginTop: 4 }}>
        <Icon name={can ? 'check' : 'close'} label={can ? 'Can' : "Can't"} />
      </span>
      {text}
    </li>
  )
  return (
    <aside aria-labelledby="h-trust" className="glass" style={{ padding: 24, display: 'flex', flexDirection: 'column', gap: 14 }}>
      <h2 id="h-trust" style={{ margin: 0, fontSize: 18, fontWeight: 600, color: 'var(--ink-deep)' }}>What Runway can and can't do</h2>
      <ul style={{ margin: 0, padding: 0, listStyle: 'none', display: 'flex', flexDirection: 'column', gap: 12, fontSize: 15 }}>
        {CAN.map((t) => item(t, true))}
        {CANNOT.map((t) => item(t, false))}
      </ul>
      <div style={{ borderTop: '1px solid var(--divider)', paddingTop: 12, fontSize: 14, color: 'var(--charcoal)' }}>
        Remove anytime from Settings, or by removing the extension. Your data is deleted with it.
      </div>
    </aside>
  )
}
