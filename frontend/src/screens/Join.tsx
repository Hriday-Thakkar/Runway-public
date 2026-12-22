import { useRef, useState, type FormEvent } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { AuthCard } from '@/components/AuthCard'
import { Button } from '@/components/ui/Button'
import { TextField } from '@/components/ui/TextField'
import { ApiFailure } from '@/data/api'
import { useAuthActions, useMe } from '@/data/useAuth'
import { EMAIL_SHAPE } from '@/lib/authErrors'
import { formatInviteCode, normalizeInviteCode } from '@/lib/inviteCode'
import { usePageTitle } from '@/lib/usePageTitle'

type Field = 'code' | 'name' | 'email' | 'password'
type Errors = Partial<Record<Field, string>>
const PASSWORD_MIN = 8 // contract 3.1: 8 to 128 characters

const NOT_FOUND = "That code doesn't work. It may be mistyped, already used, more than 7 days old, or made for another email. Ask the student for a new one."

/**
 * /join and /join/:code (INTERACTIONS 08c): a parent, advisor or tutor enters the code a student made
 * in Settings › Sharing. Signed out: the code plus a new supporter account. Signed in as a supporter:
 * the code only. Signed in as a student or admin: a note to sign out first. Success opens /supporter.
 */
export function Join() {
  usePageTitle('Enter a code from a student')
  const me = useMe()
  const params = useParams()
  const navigate = useNavigate()
  const { joinWithCode, signOut } = useAuthActions()
  const [code, setCode] = useState(params.code ?? '')
  const [name, setName] = useState('')
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [errors, setErrors] = useState<Errors>({})
  const [formError, setFormError] = useState<string | null>(null)
  const [already, setAlready] = useState(false)
  const [busy, setBusy] = useState(false)
  const lock = useRef(false)
  const refs = { code: useRef<HTMLInputElement>(null), name: useRef<HTMLInputElement>(null), email: useRef<HTMLInputElement>(null), password: useRef<HTMLInputElement>(null) }

  if (me.isPending) return <div className="app" aria-busy="true" />
  const user = me.data?.user ?? null
  const supporter = user?.role === 'supporter'

  if (user && !supporter) {
    return (
      <AuthCard
        title="This page is for supporters"
        subtitle={`You're signed in as ${user.name}. A code from a student is for their parent, advisor or tutor, on their own account.`}
        footer={<Link to="/" className="pill p-link">Back to Runway</Link>}
      >
        <div>
          <Button variant="ink" onClick={() => void signOut()}>Sign out to use a code</Button>
        </div>
      </AuthCard>
    )
  }

  async function submit(e: FormEvent) {
    e.preventDefault()
    if (lock.current) return
    const typed = normalizeInviteCode(code)
    const next: Errors = {
      code: !code.trim() ? 'Enter the code the student gave you.' : !typed ? 'Enter the 10-character code, like K7QM4-XPA9R.' : undefined,
    }
    if (!supporter) {
      next.name = !name.trim() ? 'Enter your name.' : undefined
      next.email = !email.trim() ? 'Enter your email.' : !EMAIL_SHAPE.test(email.trim()) ? 'Enter an email like name@example.com.' : undefined
      next.password = password.length < PASSWORD_MIN ? `Use at least ${PASSWORD_MIN} characters.` : password.length > 128 ? 'Use 128 characters or fewer.' : undefined
    }
    setErrors(next)
    setFormError(null)
    setAlready(false)
    const first = (['code', 'name', 'email', 'password'] as const).find((k) => next[k])
    if (first) return refs[first].current?.focus()
    lock.current = true
    setBusy(true)
    try {
      const account = supporter ? null : { name: name.trim(), email: email.trim(), password }
      const res = await joinWithCode(formatInviteCode(typed!), account)
      navigate('/supporter', { replace: true, state: { joined: res.student.name } })
    } catch (err) {
      if (err instanceof ApiFailure && err.status === 404) {
        setErrors({ code: NOT_FOUND })
        refs.code.current?.focus()
      } else if (err instanceof ApiFailure && err.code === 'already_sharing') {
        setAlready(true)
      } else if (err instanceof ApiFailure && err.code === 'wrong_role') {
        setFormError('Sign out first. A code is for a parent, advisor or tutor account.')
      } else if (err instanceof ApiFailure && err.code === 'validation_failed' && err.fields.length) {
        const f = (['email', 'password', 'name'] as const).find((k) => err.fields.includes(k)) ?? 'email'
        setErrors({ [f]: err.message || 'Check this field.' })
        refs[f].current?.focus()
      } else if (err instanceof ApiFailure && err.code === 'rate_limited') {
        setFormError('Too many tries. Wait a few minutes, then try again.')
      } else if (err instanceof ApiFailure && err.code === 'network') {
        setFormError("Couldn't reach Runway. Check your connection and try again.")
      } else {
        setFormError("Couldn't use the code. Try again.")
      }
    } finally {
      lock.current = false
      setBusy(false)
    }
  }

  return (
    <AuthCard
      title="Enter a code from a student"
      subtitle={
        supporter
          ? `Signed in as ${user!.name}. Enter the code to add the student. You see only what they chose to share.`
          : 'For parents, advisors and tutors. You see the calm summary the student chose to share, and you can never change their plan.'
      }
      footer={
        supporter ? (
          <Link to="/supporter" className="pill p-link">Back to your students</Link>
        ) : (
          <>
            Already have a Runway account?
            <Link to="/login" state={{ from: `/join${normalizeInviteCode(code) ? `/${formatInviteCode(normalizeInviteCode(code)!)}` : ''}` }} className="pill p-link">Sign in first</Link>
          </>
        )
      }
    >
      <form noValidate onSubmit={submit} style={{ display: 'flex', flexDirection: 'column', gap: 16 }}>
        <TextField ref={refs.code} label="Code" name="invite-code" autoComplete="off" autoCapitalize="characters" spellCheck={false} placeholder="K7QM4-XPA9R" value={code} onChange={(e) => setCode(e.target.value)} error={errors.code} />
        {!supporter && (
          <>
            <TextField ref={refs.name} label="Your name" name="name" autoComplete="name" value={name} onChange={(e) => setName(e.target.value)} error={errors.name} />
            <TextField ref={refs.email} label="Your email" type="email" name="email" autoComplete="email" value={email} onChange={(e) => setEmail(e.target.value)} error={errors.email} />
            <TextField ref={refs.password} label="Password" type="password" name="password" autoComplete="new-password" value={password} onChange={(e) => setPassword(e.target.value)} error={errors.password} hint={`At least ${PASSWORD_MIN} characters. This creates your Runway account.`} />
          </>
        )}
        {already && (
          <p role="status" style={{ margin: 0, fontSize: 15, color: 'var(--charcoal)' }}>
            You can already see this student's summary. <Link to="/supporter" className="pill p-link">Open your students</Link>
          </p>
        )}
        {formError && <p role="alert" style={{ margin: 0, fontSize: 14, color: 'var(--warn-text)' }}>{formError}</p>}
        <div>
          <Button type="submit" variant="ink" busy={busy} busyLabel="Checking the code…">
            {supporter ? 'Add student' : 'Create account and join'}
          </Button>
        </div>
      </form>
    </AuthCard>
  )
}
