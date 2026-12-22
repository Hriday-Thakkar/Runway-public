import { useEffect, useId, useRef, useState } from 'react'
import { Button } from '@/components/ui/Button'
import { RadioPills } from '@/components/ui/RadioPills'
import { Switch } from '@/components/ui/Switch'
import { TextField } from '@/components/ui/TextField'
import { ApiFailure } from '@/data/api'
import type { Relationship, SharingScope } from '@/data/contract'
import { useSettingsActions } from '@/data/useSettings'
import { EMAIL_SHAPE } from '@/lib/authErrors'
import { parseLocal, weekdayMonthDay } from '@/lib/format'

const SCOPES: { id: SharingScope; title: string; help: string; warning?: string }[] = [
  { id: 'status', title: 'Status', help: 'Labels like On track or Needs attention. On by default.' },
  { id: 'schedule', title: 'Schedule', help: 'Busy weeks and upcoming exams.' },
  { id: 'grades', title: 'Grades', help: 'Letter grades and percentages. Off by default.', warning: 'Grades can feel like pressure. Only turn this on if you want to.' },
]

type Made = { code: string; link: string; expiresAt: string; email: string | null; relationship: Relationship }

/**
 * "Share with a supporter" (DESIGN §6 07): relationship, an optional email, scopes, then Create code.
 * The code is shown once (only its hash is stored) with Copy code / Copy link; the person enters it at /join.
 */
export function InviteCard({ neverShareable, onToast }: { neverShareable: string[]; onToast: (m: string) => void }) {
  const { invite } = useSettingsActions()
  const [relationship, setRelationship] = useState<Relationship>('Parent')
  const [email, setEmail] = useState('')
  const [scopes, setScopes] = useState<Record<SharingScope, boolean>>({ status: true, schedule: false, grades: false })
  const [emailError, setEmailError] = useState<string | undefined>()
  const [failed, setFailed] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const [made, setMade] = useState<Made | null>(null)
  const emailRef = useRef<HTMLInputElement>(null)
  const madeRef = useRef<HTMLDivElement>(null)
  const base = useId()
  const chosen = (Object.keys(scopes) as SharingScope[]).filter((s) => scopes[s])

  useEffect(() => {
    // Focus moves to Copy code, so a keyboard user lands on the next step.
    if (made) madeRef.current?.querySelector('button')?.focus()
  }, [made])

  const create = async () => {
    if (busy) return
    setFailed(null)
    const address = email.trim()
    // The email is optional; when given, only that address can use the code.
    const err = address && !EMAIL_SHAPE.test(address) ? 'Enter an email address like name@example.com.' : undefined
    setEmailError(err)
    if (err) {
      emailRef.current?.focus()
      return
    }
    setBusy(true)
    try {
      const res = await invite({ email: address || null, relationship, scopes: chosen })
      setMade({ code: res.invite.code, link: res.invite.link, expiresAt: res.invite.expiresAt, email: res.invite.email, relationship })
      setEmail('')
    } catch (e) {
      if (e instanceof ApiFailure && e.fields.includes('email')) {
        setEmailError(e.message)
        emailRef.current?.focus()
      } else {
        setFailed("Couldn't create the code. Try again.")
      }
    } finally {
      setBusy(false)
    }
  }

  const copy = async (what: 'code' | 'link') => {
    if (!made) return
    try {
      await navigator.clipboard.writeText(what === 'code' ? made.code : made.link)
      onToast(what === 'code' ? 'Code copied' : 'Link copied')
    } catch {
      onToast(`Couldn't copy. Select the ${what} and copy it yourself.`)
    }
  }

  return (
    <section aria-labelledby="h-invite" className="glass" style={{ padding: 28, display: 'flex', flexDirection: 'column', gap: 20 }}>
      <div>
        <h2 id="h-invite" className="h2">Share with a supporter</h2>
        <p style={{ margin: '4px 0 0', fontSize: 15, color: 'var(--charcoal)' }}>They see a calm summary. They can't change your plan or settings.</p>
      </div>
      <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
        <span style={{ fontSize: 14, fontWeight: 700, color: 'var(--ink-deep)' }}>Who are they?</span>
        <RadioPills<Relationship>
          label="Who are they?"
          value={relationship}
          onChange={setRelationship}
          options={[{ value: 'Parent', label: 'Parent' }, { value: 'Advisor', label: 'Advisor' }, { value: 'Tutor', label: 'Tutor' }]}
        />
      </div>
      <div style={{ maxWidth: 420 }}>
        <TextField
          ref={emailRef}
          label="Their email (optional)"
          type="email"
          name="supporter-email"
          autoComplete="off"
          value={email}
          onChange={(e) => {
            // The error stays until the next Create (QA1): clearing it on each keystroke moved the button 27px
            // up under the pointer.
            setEmail(e.target.value)
          }}
          onKeyDown={(e) => {
            if (e.key === 'Enter') void create()
          }}
          hint="If you add it, only that email can use the code."
          error={emailError}
        />
      </div>
      <div style={{ display: 'flex', flexDirection: 'column' }}>
        <span style={{ fontSize: 14, fontWeight: 700, color: 'var(--ink-deep)', paddingBottom: 6 }}>What they can see</span>
        {SCOPES.map((s) => (
          <div key={s.id} style={{ display: 'grid', gridTemplateColumns: 'minmax(0,1fr) auto', gap: 16, alignItems: 'center', padding: '14px 0', borderTop: '1px solid rgba(10,19,23,.07)' }}>
            <span style={{ display: 'flex', flexDirection: 'column', gap: 2 }}>
              <span style={{ fontSize: 15, fontWeight: 600, color: 'var(--ink-deep)' }}>{s.title}</span>
              <span id={`${base}-${s.id}`} style={{ fontSize: 14, color: 'var(--steel)' }}>{s.help}</span>
              {s.warning && <span id={`${base}-${s.id}-warn`} style={{ fontSize: 14, color: 'var(--warn-text)' }}>{s.warning}</span>}
            </span>
            <Switch
              label={s.title}
              checked={scopes[s.id]}
              onCheckedChange={(v) => setScopes((x) => ({ ...x, [s.id]: v }))}
              describedBy={[`${base}-${s.id}`, s.warning ? `${base}-${s.id}-warn` : ''].filter(Boolean).join(' ')}
            />
          </div>
        ))}
        <p style={{ margin: '6px 0 0', fontSize: 14, color: 'var(--steel)' }}>Never shareable: {neverShareable.join(', ')}.</p>
      </div>
      {failed && <p role="alert" style={{ margin: 0, fontSize: 14, color: 'var(--warn-text)' }}>{failed}</p>}
      <div>
        <Button variant="ink" busy={busy} busyLabel="Creating code…" onClick={() => void create()}>Create code</Button>
      </div>
      <div aria-live="polite">
        {made && (
          <div ref={madeRef} className="well" role="group" aria-label="Invite code" style={{ padding: '16px 18px', display: 'flex', flexDirection: 'column', gap: 10 }}>
            <span style={{ fontSize: 14, fontWeight: 700, color: 'var(--steel)' }}>
              Code for your {made.relationship.toLowerCase()}{made.email ? ` (${made.email} only)` : ''}
            </span>
            <span className="num" data-testid="invite-code" style={{ fontSize: 26, fontWeight: 700, color: 'var(--ink-deep)', overflowWrap: 'anywhere' }}>{made.code}</span>
            <p style={{ margin: 0, fontSize: 15, color: 'var(--charcoal)' }}>
              They open <span style={{ fontWeight: 600 }}>{location.host}/join</span> and enter it. It works once, until {weekdayMonthDay(parseLocal(made.expiresAt))}. Runway shows it only now, so copy it before you leave.
            </p>
            <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
              <Button sm onClick={() => void copy('code')}>Copy code</Button>
              <Button sm onClick={() => void copy('link')}>Copy link</Button>
            </div>
          </div>
        )}
      </div>
    </section>
  )
}
