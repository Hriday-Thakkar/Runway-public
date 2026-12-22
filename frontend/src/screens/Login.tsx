import { useRef, useState, type FormEvent } from 'react'
import { Link, useLocation, useNavigate } from 'react-router-dom'
import { AuthCard } from '@/components/AuthCard'
import { Button } from '@/components/ui/Button'
import { TextField } from '@/components/ui/TextField'
import { useAuthActions, useAuthNote } from '@/data/useAuth'
import { authErrorLine, EMAIL_SHAPE } from '@/lib/authErrors'
import { usePageTitle } from '@/lib/usePageTitle'

type From = { from?: string } | null

export function Login() {
  usePageTitle('Sign in')
  const { signIn } = useAuthActions()
  const navigate = useNavigate()
  const state = useLocation().state as From
  const note = useAuthNote()
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [errors, setErrors] = useState<{ email?: string; password?: string }>({})
  const [formError, setFormError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const lock = useRef(false)
  const emailRef = useRef<HTMLInputElement>(null)
  const passwordRef = useRef<HTMLInputElement>(null)

  async function submit(e: FormEvent) {
    e.preventDefault()
    if (lock.current) return
    const next = {
      email: !email.trim() ? 'Enter your email.' : !EMAIL_SHAPE.test(email.trim()) ? 'Enter an email like name@wisc.edu.' : undefined,
      password: !password ? 'Enter your password.' : undefined,
    }
    setErrors(next)
    setFormError(null)
    if (next.email) return emailRef.current?.focus()
    if (next.password) return passwordRef.current?.focus()
    lock.current = true
    setBusy(true)
    try {
      await signIn(email.trim(), password)
      navigate(state?.from ?? '/', { replace: true })
    } catch (err) {
      setFormError(authErrorLine(err, 'sign in'))
      setPassword('')
      passwordRef.current?.focus()
    } finally {
      lock.current = false
      setBusy(false)
    }
  }

  return (
    <AuthCard
      title="Sign in"
      subtitle="Your plan, your classes and what changed since you last looked."
      footer={
        <>
          New to Runway?
          <Link to="/register" className="pill p-link">Create an account</Link>
          <span style={{ flexBasis: '100%', height: 0 }} aria-hidden="true" />
          Parent, advisor or tutor?
          <Link to="/join" className="pill p-link">Enter a student's code</Link>
        </>
      }
    >
      {note && !formError && (
        <p role="status" className="well" style={{ margin: 0, padding: '12px 16px', fontSize: 15, color: 'var(--charcoal)' }}>
          {note === 'deleted' ? "Everything Runway stored about you is deleted, and you're signed out." : "You're signed out."}
        </p>
      )}
      <form noValidate onSubmit={submit} style={{ display: 'flex', flexDirection: 'column', gap: 16 }}>
        <TextField ref={emailRef} label="Email" type="email" name="email" autoComplete="username" value={email} onChange={(e) => setEmail(e.target.value)} error={errors.email} />
        <TextField ref={passwordRef} label="Password" type="password" name="password" autoComplete="current-password" value={password} onChange={(e) => setPassword(e.target.value)} error={errors.password} />
        {formError && <p role="alert" style={{ margin: 0, fontSize: 14, color: 'var(--warn-text)' }}>{formError}</p>}
        <div>
          <Button type="submit" variant="ink" busy={busy} busyLabel="Signing in…">Sign in</Button>
        </div>
      </form>
    </AuthCard>
  )
}
