import { useRef, useState, type FormEvent } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { AuthCard } from '@/components/AuthCard'
import { Button } from '@/components/ui/Button'
import { TextField } from '@/components/ui/TextField'
import { ApiFailure } from '@/data/api'
import { useAuthActions } from '@/data/useAuth'
import { authErrorLine, EMAIL_SHAPE } from '@/lib/authErrors'
import { usePageTitle } from '@/lib/usePageTitle'

type Errors = { name?: string; email?: string; password?: string }
const PASSWORD_MIN = 8 // contract 3.1: 8 to 128 characters

export function Register() {
  usePageTitle('Create your account')
  const { signUp } = useAuthActions()
  const navigate = useNavigate()
  const [name, setName] = useState('')
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [errors, setErrors] = useState<Errors>({})
  const [formError, setFormError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const lock = useRef(false)
  const refs = { name: useRef<HTMLInputElement>(null), email: useRef<HTMLInputElement>(null), password: useRef<HTMLInputElement>(null) }

  async function submit(e: FormEvent) {
    e.preventDefault()
    if (lock.current) return
    const next: Errors = {
      name: !name.trim() ? 'Enter your name.' : undefined,
      email: !email.trim() ? 'Enter your email.' : !EMAIL_SHAPE.test(email.trim()) ? 'Enter an email like name@wisc.edu.' : undefined,
      password: password.length < PASSWORD_MIN ? `Use at least ${PASSWORD_MIN} characters.` : password.length > 128 ? 'Use 128 characters or fewer.' : undefined,
    }
    setErrors(next)
    setFormError(null)
    const first = (['name', 'email', 'password'] as const).find((k) => next[k])
    if (first) return refs[first].current?.focus()
    lock.current = true
    setBusy(true)
    try {
      await signUp(name.trim(), email.trim(), password)
      navigate('/', { replace: true })
    } catch (err) {
      if (err instanceof ApiFailure && err.code === 'validation_failed' && err.fields.length) {
        const f = err.fields[0] as keyof Errors
        setErrors({ [f]: err.message || 'Check this field.' })
        refs[f]?.current?.focus()
      } else {
        setFormError(authErrorLine(err, 'create your account'))
      }
    } finally {
      lock.current = false
      setBusy(false)
    }
  }

  return (
    <AuthCard
      title="Create your account"
      subtitle="Runway reads your Canvas classes and plans your study time. You connect Canvas next."
      footer={
        <>
          Already have an account?
          <Link to="/login" className="pill p-link">Sign in</Link>
        </>
      }
    >
      <form noValidate onSubmit={submit} style={{ display: 'flex', flexDirection: 'column', gap: 16 }}>
        <TextField ref={refs.name} label="Your name" name="name" autoComplete="name" value={name} onChange={(e) => setName(e.target.value)} error={errors.name} />
        <TextField ref={refs.email} label="Email" type="email" name="email" autoComplete="email" value={email} onChange={(e) => setEmail(e.target.value)} error={errors.email} />
        <TextField ref={refs.password} label="Password" type="password" name="password" autoComplete="new-password" value={password} onChange={(e) => setPassword(e.target.value)} error={errors.password} hint={`At least ${PASSWORD_MIN} characters.`} />
        {formError && <p role="alert" style={{ margin: 0, fontSize: 14, color: 'var(--warn-text)' }}>{formError}</p>}
        <div>
          <Button type="submit" variant="ink" busy={busy} busyLabel="Creating your account…">Create account</Button>
        </div>
      </form>
    </AuthCard>
  )
}
