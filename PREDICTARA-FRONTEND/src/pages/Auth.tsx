import { Brain, GraduationCap, LineChart, ShieldCheck, Sparkles, UserRound, Users } from 'lucide-react'
import { useState, type FormEvent, type ReactNode } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { Alert, Button, Input, Select } from '../components/ui'
import { ApiError } from '../lib/api'
import { useApi } from '../lib/hooks'

interface AuthConfig { demo_logins: boolean; self_registration: boolean; school_code_required: boolean }
import { HOME_BY_ROLE, useAuth } from '../lib/auth'

const DEMO_PASSWORD = 'Predictara@123'
const DEMOS = [
  { role: 'Student', email: 'alex.johnson@predictara.edu', icon: GraduationCap },
  { role: 'Teacher', email: 'sarah.davis@predictara.edu', icon: UserRound },
  { role: 'Parent', email: 'parent@predictara.edu', icon: Users },
  { role: 'Admin', email: 'admin@predictara.edu', icon: ShieldCheck },
]

function Shell({ children }: { children: ReactNode }) {
  return (
    <div className="grid min-h-screen lg:grid-cols-2">
      <div className="relative hidden overflow-hidden bg-gradient-to-br from-brand-700 via-brand-600 to-violet-700 p-12 text-white lg:flex lg:flex-col">
        <div className="absolute -right-24 -top-24 size-96 rounded-full bg-white/10 blur-3xl" />
        <div className="absolute -bottom-32 -left-16 size-96 rounded-full bg-violet-400/20 blur-3xl" />
        <div className="relative flex items-center gap-2.5">
          <img src="/favicon.svg" alt="" className="size-9 rounded-xl ring-2 ring-white/30" />
          <span className="text-xl font-bold">Predictara</span>
        </div>
        <div className="relative mt-auto max-w-md">
          <h1 className="text-4xl font-bold leading-tight">Find the gap.<br />Fix the gap.<br />Prove the progress.</h1>
          <p className="mt-4 text-white/80">AI diagnostics that trace every mistake to its root concept, then build a personal recovery path.</p>
          <ul className="mt-8 space-y-4 text-sm">
            {[
              [Brain, 'Adaptive diagnostics that adjust to each answer'],
              [LineChart, 'Mastery tracked concept by concept over time'],
              [Sparkles, 'An AI tutor that hints, never spoils the test'],
            ].map(([Icon, text], i) => {
              const I = Icon as typeof Brain
              return (
                <li key={i} className="flex items-center gap-3">
                  <span className="grid size-8 place-items-center rounded-lg bg-white/15"><I className="size-4" /></span>
                  {text as string}
                </li>
              )
            })}
          </ul>
        </div>
      </div>
      <div className="flex items-center justify-center p-6">
        <div className="w-full max-w-sm animate-fade-up">{children}</div>
      </div>
    </div>
  )
}

export function LoginPage() {
  const { login } = useAuth()
  const navigate = useNavigate()
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  // Demo buttons only exist where the server has demo accounts (never on a live school database).
  const config = useApi<AuthConfig>('/auth/config').data

  async function doLogin(e: string, p: string) {
    setBusy(true)
    setError(null)
    try {
      const u = await login(e, p)
      navigate(HOME_BY_ROLE[u.role] ?? '/')
    } catch (err) {
      if (err instanceof ApiError && err.status === 429) {
        const mins = Math.ceil((err.retryAfter ?? 60) / 60)
        setError(`Too many failed attempts. Please wait about ${mins} minute${mins > 1 ? 's' : ''} and try again.`)
      } else setError(err instanceof ApiError ? err.message : 'Sign-in failed')
    } finally {
      setBusy(false)
    }
  }

  const onSubmit = (e: FormEvent) => {
    e.preventDefault()
    doLogin(email, password)
  }

  return (
    <Shell>
      <h2 className="text-2xl font-bold">Welcome back</h2>
      <p className="mt-1 text-sm text-[var(--text-secondary)]">Sign in to continue learning.</p>
      <form onSubmit={onSubmit} className="mt-6 space-y-4">
        <Input label="Email" type="email" autoComplete="email" required value={email} onChange={(e) => setEmail(e.target.value)} />
        <Input label="Password" type="password" autoComplete="current-password" required value={password} onChange={(e) => setPassword(e.target.value)} />
        {error && <Alert tone="error">{error}</Alert>}
        <Button type="submit" className="w-full" size="lg" loading={busy}>Sign in</Button>
      </form>
      {config?.self_registration !== false && <p className="mt-4 text-center text-sm text-[var(--text-secondary)]">
        New here? <Link to="/register" className="font-medium text-brand-600 hover:underline dark:text-brand-300">Create a student account</Link>
      </p>}

      {config?.demo_logins && <div className="mt-8">
        <p className="mb-2 text-xs font-semibold uppercase tracking-wider text-[var(--text-secondary)]">Try a demo account</p>
        <div className="grid grid-cols-2 gap-2">
          {DEMOS.map(({ role, email: e, icon: Icon }) => (
            <button
              key={role}
              onClick={() => doLogin(e, DEMO_PASSWORD)}
              disabled={busy}
              className="flex items-center gap-2 rounded-xl border border-black/10 px-3 py-2 text-sm transition hover:border-brand-500 hover:bg-brand-50 disabled:opacity-50 dark:border-white/15 dark:hover:bg-brand-900/20"
            >
              <Icon className="size-4 text-brand-600 dark:text-brand-300" /> {role}
            </button>
          ))}
        </div>
      </div>}
    </Shell>
  )
}

export function RegisterPage() {
  const { register } = useAuth()
  const navigate = useNavigate()
  const [form, setForm] = useState({ full_name: '', email: '', password: '', grade_level: 6, school_code: '' })
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const config = useApi<AuthConfig>('/auth/config').data

  async function onSubmit(e: FormEvent) {
    e.preventDefault()
    setBusy(true)
    setError(null)
    try {
      await register({ ...form, school_code: form.school_code || undefined })
      navigate('/student')
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Registration failed')
    } finally {
      setBusy(false)
    }
  }

  return (
    <Shell>
      <h2 className="text-2xl font-bold">Create your account</h2>
      <p className="mt-1 text-sm text-[var(--text-secondary)]">Student accounts. Teachers and parents are added by your school admin.</p>
      <form onSubmit={onSubmit} className="mt-6 space-y-4">
        <Input label="Full name" required value={form.full_name} onChange={(e) => setForm({ ...form, full_name: e.target.value })} />
        <Input label="Email" type="email" required value={form.email} onChange={(e) => setForm({ ...form, email: e.target.value })} />
        <Input label="Password" type="password" minLength={8} required hint="At least 8 characters. A short phrase works well." value={form.password} onChange={(e) => setForm({ ...form, password: e.target.value })} />
        <div className="grid grid-cols-2 gap-3">
          <Select label="Grade" value={form.grade_level} onChange={(e) => setForm({ ...form, grade_level: Number(e.target.value) })}>
            {[5, 6, 7, 8, 9, 10].map((g) => <option key={g} value={g}>Grade {g}</option>)}
          </Select>
          <Input label="School code" placeholder={config?.school_code_required ? 'From your teacher' : 'Optional'} required={Boolean(config?.school_code_required)} value={form.school_code} onChange={(e) => setForm({ ...form, school_code: e.target.value })} />
        </div>
        {error && <Alert tone="error">{error}</Alert>}
        <Button type="submit" className="w-full" size="lg" loading={busy}>Create account</Button>
      </form>
      <p className="mt-4 text-center text-sm text-[var(--text-secondary)]">
        Already have an account? <Link to="/login" className="font-medium text-brand-600 hover:underline dark:text-brand-300">Sign in</Link>
      </p>
    </Shell>
  )
}
