import clsx from 'clsx'
import { Brain, CheckCircle2, GraduationCap, LineChart, ShieldCheck, Sparkles, UserRound, Users } from 'lucide-react'
import { useRef, useState, type FormEvent, type ReactNode } from 'react'
import { Link, useNavigate, useSearchParams } from 'react-router-dom'
import { LanguageToggle } from '../components/LanguageProvider'
import { Alert, Button, Input, Select } from '../components/ui'
import { ApiError, post } from '../lib/api'
import { HOME_BY_ROLE, useAuth } from '../lib/auth'
import { useApi } from '../lib/hooks'
import { useT } from '../lib/i18n'

interface AuthConfig { self_registration: boolean; school_code_required: boolean }

function Shell({ children }: { children: ReactNode }) {
  const { t } = useT()
  const points: [typeof Brain, string][] = [
    [Brain, 'Adaptive diagnostics that adjust to each answer'],
    [LineChart, 'Mastery tracked concept by concept over time'],
    [Sparkles, 'An AI tutor that hints, never spoils the test'],
  ]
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
          <h1 className="text-4xl font-bold leading-tight">{t('Find the gap.')}<br />{t('Fix the gap.')}<br />{t('Prove the progress.')}</h1>
          <p className="mt-4 text-white/80">{t('AI diagnostics that trace every mistake to its root concept, then build a personal recovery path.')}</p>
          <ul className="mt-8 space-y-4 text-sm">
            {points.map(([Icon, text]) => (
              <li key={text} className="flex items-center gap-3">
                <span className="grid size-8 place-items-center rounded-lg bg-white/15"><Icon className="size-4" /></span>
                {t(text)}
              </li>
            ))}
          </ul>
        </div>
      </div>
      <div className="relative flex items-center justify-center p-6">
        <LanguageToggle className="absolute right-4 top-4" />
        <div className="w-full max-w-sm animate-fade-up">{children}</div>
      </div>
    </div>
  )
}

// Who is signing in. Picking a tab never signs anyone in: the email (or login ID) and password are always needed.
const ROLES = [
  { role: 'STUDENT', label: 'Student', icon: GraduationCap },
  { role: 'TEACHER', label: 'Teacher', icon: UserRound },
  { role: 'PARENT', label: 'Parent', icon: Users },
  { role: 'ADMIN', label: 'Admin', icon: ShieldCheck },
] as const
type LoginRole = (typeof ROLES)[number]['role']
const ROLE_KEY = 'predictara-login-role'

export function LoginPage() {
  const { login } = useAuth()
  const { t } = useT()
  const navigate = useNavigate()
  const [role, setRole] = useState<LoginRole>(() => (ROLES.find((r) => r.role === localStorage.getItem(ROLE_KEY))?.role ?? 'STUDENT'))
  const emailBox = useRef<HTMLInputElement>(null)
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const config = useApi<AuthConfig>('/auth/config').data

  async function onSubmit(e: FormEvent) {
    e.preventDefault()
    setBusy(true)
    setError(null)
    try {
      const u = await login(email, password, role)
      localStorage.setItem(ROLE_KEY, role)
      navigate(HOME_BY_ROLE[u.role] ?? '/')
    } catch (err) {
      if (err instanceof ApiError && err.status === 403) {
        setError(t('This account is not a {role} account. Choose the right tab above and sign in again.', { role: t(ROLES.find((r) => r.role === role)!.label.toLowerCase()) }))
      } else if (err instanceof ApiError && err.status === 429) {
        const mins = Math.ceil((err.retryAfter ?? 60) / 60)
        setError(t(mins > 1 ? 'Too many failed attempts. Please wait about {n} minutes and try again.' : 'Too many failed attempts. Please wait about {n} minute and try again.', { n: mins }))
      } else setError(err instanceof ApiError ? t(err.message) : t('Sign-in failed'))
    } finally {
      setBusy(false)
    }
  }

  return (
    <Shell>
      <h2 className="text-2xl font-bold">{t('Welcome back')}</h2>
      <p className="mt-1 text-sm text-[var(--text-secondary)]">{t('Who is signing in?')}</p>
      <div className="mt-4 grid grid-cols-4 gap-2" role="tablist" aria-label={t('Who is signing in?')}>
        {ROLES.map(({ role: r, label, icon: Icon }) => (
          <button key={r} type="button" role="tab" aria-selected={role === r}
            onClick={() => { setRole(r); setError(null); emailBox.current?.focus() }}
            className={clsx('flex flex-col items-center gap-1 rounded-xl border-2 px-1 py-2.5 text-xs font-medium transition',
              role === r ? 'border-brand-500 bg-brand-50/70 text-brand-700 dark:bg-brand-900/30 dark:text-brand-200' : 'border-black/[0.06] text-[var(--text-secondary)] hover:border-brand-500/50 dark:border-white/10')}>
            <Icon className={clsx('size-5', role === r ? 'text-brand-600 dark:text-brand-300' : '')} /> {t(label)}
          </button>
        ))}
      </div>
      <form onSubmit={onSubmit} className="mt-5 space-y-4">
        {/* Students added from a school list sign in with a login ID such as aarav.s4821, not an email. */}
        <Input ref={emailBox} label={role === 'STUDENT' ? t('Email or login ID') : t('Email')} type="text" inputMode="email" autoCapitalize="none" autoCorrect="off" spellCheck={false} autoComplete="username" required value={email} onChange={(e) => setEmail(e.target.value)} />
        <Input label={t('Password')} type="password" autoComplete="current-password" required value={password} onChange={(e) => setPassword(e.target.value)} />
        {error && <Alert tone="error">{error}</Alert>}
        <Button type="submit" className="w-full" size="lg" loading={busy}>{t('Sign in as {role}', { role: t(ROLES.find((r) => r.role === role)!.label.toLowerCase()) })}</Button>
      </form>
      <div className="mt-4 space-y-1 text-center text-sm text-[var(--text-secondary)]">
        {config?.self_registration !== false && <p>{t('New here?')} <Link to="/register" className="font-medium text-brand-600 hover:underline dark:text-brand-300">{t('Create a student account')}</Link></p>}
        <p>{t('Parent with a family code?')} <Link to="/register?as=parent" className="font-medium text-brand-600 hover:underline dark:text-brand-300">{t('Sign up as a parent')}</Link></p>
      </div>
    </Shell>
  )
}

export function RegisterPage() {
  const { t } = useT()
  const [params, setParams] = useSearchParams()
  const config = useApi<AuthConfig>('/auth/config').data
  // Parent sign-up works even when open student sign-up is turned off: the family code is the permission.
  const studentsAllowed = config?.self_registration !== false
  const asParent = params.get('as') === 'parent' || !studentsAllowed

  return (
    <Shell>
      <h2 className="text-2xl font-bold">{t('Create your account')}</h2>
      <div className="mt-4 grid grid-cols-2 gap-2" role="tablist">
        {([['student', GraduationCap, "I'm a student"], ['parent', Users, "I'm a parent"]] as const).map(([who, Icon, label]) => {
          const active = (who === 'parent') === asParent
          const disabled = who === 'student' && !studentsAllowed
          return (
            <button key={who} role="tab" aria-selected={active} disabled={disabled} onClick={() => setParams(who === 'parent' ? { as: 'parent' } : {})}
              className={clsx('flex items-center justify-center gap-2 rounded-xl border-2 px-3 py-2.5 text-sm font-medium transition disabled:opacity-40',
                active ? 'border-brand-500 bg-brand-50/60 text-brand-700 dark:bg-brand-900/20 dark:text-brand-200' : 'border-black/[0.06] text-[var(--text-secondary)] hover:border-black/15 dark:border-white/10')}>
              <Icon className="size-4" /> {t(label)}
            </button>
          )
        })}
      </div>
      {asParent ? <ParentForm /> : <StudentForm schoolCodeRequired={Boolean(config?.school_code_required)} />}
      <p className="mt-4 text-center text-sm text-[var(--text-secondary)]">
        {t('Already have an account?')} <Link to="/login" className="font-medium text-brand-600 hover:underline dark:text-brand-300">{t('Sign in')}</Link>
      </p>
    </Shell>
  )
}

function StudentForm({ schoolCodeRequired }: { schoolCodeRequired: boolean }) {
  const { register } = useAuth()
  const { t } = useT()
  const navigate = useNavigate()
  const [form, setForm] = useState({ full_name: '', email: '', password: '', grade_level: 6, school_code: '' })
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)

  async function onSubmit(e: FormEvent) {
    e.preventDefault()
    setBusy(true)
    setError(null)
    try {
      await register({ ...form, school_code: form.school_code || undefined })
      navigate('/student')
    } catch (err) {
      setError(err instanceof ApiError ? t(err.message) : t('Registration failed'))
    } finally {
      setBusy(false)
    }
  }

  return (
    <form onSubmit={onSubmit} className="mt-5 space-y-4">
      <Input label={t('Full name')} required value={form.full_name} onChange={(e) => setForm({ ...form, full_name: e.target.value })} />
      <Input label={t('Email')} type="email" required value={form.email} onChange={(e) => setForm({ ...form, email: e.target.value })} />
      <Input label={t('Password')} type="password" minLength={8} required hint={t('At least 8 characters. A short phrase works well.')} value={form.password} onChange={(e) => setForm({ ...form, password: e.target.value })} />
      <div className="grid grid-cols-2 gap-3">
        <Select label={t('Grade')} value={form.grade_level} onChange={(e) => setForm({ ...form, grade_level: Number(e.target.value) })}>
          {[5, 6, 7, 8, 9, 10].map((g) => <option key={g} value={g}>{t('Grade {n}', { n: g })}</option>)}
        </Select>
        <Input label={t('School code')} placeholder={schoolCodeRequired ? t('From your teacher') : t('Optional')} required={schoolCodeRequired} value={form.school_code} onChange={(e) => setForm({ ...form, school_code: e.target.value })} />
      </div>
      {error && <Alert tone="error">{error}</Alert>}
      <Button type="submit" className="w-full" size="lg" loading={busy}>{t('Create account')}</Button>
      <p className="text-center text-xs text-[var(--text-secondary)]">{t('Teachers are added by your school admin.')}</p>
    </form>
  )
}

function ParentForm() {
  const { register } = useAuth()
  const { t } = useT()
  const navigate = useNavigate()
  const [code, setCode] = useState('')
  const [child, setChild] = useState<string | null>(null)
  const [form, setForm] = useState({ full_name: '', email: '', password: '' })
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)

  async function checkCode(e: FormEvent) {
    e.preventDefault()
    setBusy(true)
    setError(null)
    try {
      const res = await post<{ student_name: string }>('/family/check', { code })
      setChild(res.student_name)
    } catch (err) {
      setError(err instanceof ApiError ? t(err.message) : t('Could not check the code'))
    } finally {
      setBusy(false)
    }
  }

  async function onSubmit(e: FormEvent) {
    e.preventDefault()
    setBusy(true)
    setError(null)
    try {
      await register({ ...form, family_code: code })
      navigate('/parent')
    } catch (err) {
      setError(err instanceof ApiError ? t(err.message) : t('Registration failed'))
      setBusy(false)
    }
  }

  if (!child) {
    return (
      <form onSubmit={checkCode} className="mt-5 space-y-4">
        <p className="text-sm text-[var(--text-secondary)]">{t("Your child's family code links your account to them. Your child can find it under Me > For my parents, or ask their teacher.")}</p>
        <Input label={t('Family code')} placeholder="ABCD-EFGH" autoCapitalize="characters" autoComplete="off" spellCheck={false} maxLength={20} className="font-mono uppercase tracking-widest" required value={code} onChange={(e) => setCode(e.target.value)} autoFocus />
        {error && <Alert tone="error">{error}</Alert>}
        <Button type="submit" className="w-full" size="lg" loading={busy} disabled={code.replace(/[^a-z0-9]/gi, '').length < 8}>{t('Check the code')}</Button>
      </form>
    )
  }

  return (
    <form onSubmit={onSubmit} className="mt-5 space-y-4">
      <div className="flex items-center gap-3 rounded-xl bg-emerald-50 p-3 text-sm dark:bg-emerald-500/10">
        <CheckCircle2 className="size-5 shrink-0 text-[var(--status-good)]" />
        <span className="flex-1">{t('You will be linked to {name}.', { name: child })}</span>
        <button type="button" className="text-xs font-medium text-brand-600 hover:underline dark:text-brand-300" onClick={() => { setChild(null); setError(null) }}>{t('Change code')}</button>
      </div>
      <Input label={t('Your full name')} required value={form.full_name} onChange={(e) => setForm({ ...form, full_name: e.target.value })} autoFocus />
      <Input label={t('Email')} type="email" autoComplete="email" required value={form.email} onChange={(e) => setForm({ ...form, email: e.target.value })} />
      <Input label={t('Password')} type="password" autoComplete="new-password" minLength={8} required hint={t('At least 8 characters. A short phrase works well.')} value={form.password} onChange={(e) => setForm({ ...form, password: e.target.value })} />
      {error && <Alert tone="error">{error}</Alert>}
      <Button type="submit" className="w-full" size="lg" loading={busy}>{t('Create parent account')}</Button>
      <p className="text-center text-xs text-[var(--text-secondary)]">{t('Another child? Add them after signing in, with their own family code.')}</p>
    </form>
  )
}
