import { ArrowLeft, ArrowRight, Brain, Check, CheckCircle2, GraduationCap, KeyRound, LineChart, PlayCircle, ShieldCheck, Sparkles, UserRound, Users } from 'lucide-react'
import { useRef, useState, type FormEvent, type ReactNode } from 'react'
import { Link, useNavigate, useSearchParams } from 'react-router-dom'
import { LanguageToggle } from '../components/LanguageProvider'
import { Alert, Button, Input, PasswordInput, Select } from '../components/ui'
import { ApiError, post } from '../lib/api'
import { HOME_BY_ROLE, useAuth } from '../lib/auth'
import { CLASS_LEVELS } from '../lib/classes'
import { cn } from '../lib/cn'
import { useApi } from '../lib/hooks'
import { useT } from '../lib/i18n'

interface AuthConfig { self_registration: boolean; school_code_required: boolean }

function BrandMark({ large }: { large?: boolean }) {
  return (
    <div className="flex items-center gap-2.5">
      <img src="/favicon.svg" alt="" className={cn('rounded-xl ring-2 ring-white/30', large ? 'size-10' : 'size-9')} />
      <span className={cn('font-bold tracking-tight', large ? 'text-xl' : 'text-lg')}>Predictara</span>
    </div>
  )
}

/** An illustration of a result (not real data): a score, three topics by mastery, and the next lesson. */
function ProductPreview() {
  const { t } = useT()
  const rows: [string, string, string, number][] = [
    ['Equivalent fractions', 'Mastered', 'bg-emerald-300', 0.92],
    ['Comparing fractions', 'Developing', 'bg-amber-300', 0.62],
    ['Adding unlike fractions', 'Needs work', 'bg-rose-300', 0.3],
  ]
  const r = 26
  const c = 2 * Math.PI * r
  return (
    <div className="relative mx-auto w-full max-w-sm" aria-hidden>
      <div className="rounded-3xl bg-white/[0.12] p-5 pb-12 shadow-2xl shadow-indigo-950/30 ring-1 ring-inset ring-white/25 backdrop-blur-md">
        <div className="flex items-center gap-4">
          <span className="relative grid size-16 shrink-0 place-items-center">
            <svg viewBox="0 0 64 64" className="size-16 -rotate-90">
              <circle cx="32" cy="32" r={r} fill="none" stroke="rgb(255 255 255 / 0.2)" strokeWidth="7" />
              <circle cx="32" cy="32" r={r} fill="none" stroke="#fcd34d" strokeWidth="7" strokeLinecap="round" strokeDasharray={c} strokeDashoffset={c * 0.18} />
            </svg>
            <span className="absolute text-sm font-bold">82%</span>
          </span>
          <div className="min-w-0">
            <p className="text-[11px] font-semibold uppercase tracking-wider text-white/70">{t('Skill check')} · {t('Fractions')}</p>
            <p className="mt-0.5 text-lg font-semibold">{t('16 of 20 right')}</p>
          </div>
        </div>
        <ul className="mt-5 space-y-3">
          {rows.map(([name, status, tone, v]) => (
            <li key={name}>
              <div className="flex items-center justify-between gap-3 text-sm">
                <span className="truncate text-white/90">{t(name)}</span>
                <span className="shrink-0 rounded-full bg-white/15 px-2 py-0.5 text-[11px] font-semibold">{t(status)}</span>
              </div>
              <div className="mt-1.5 h-1.5 overflow-hidden rounded-full bg-white/15"><div className={cn('h-full rounded-full', tone)} style={{ width: `${v * 100}%` }} /></div>
            </li>
          ))}
        </ul>
      </div>
      <div className="absolute -bottom-8 -right-4 flex items-center gap-3 rounded-2xl bg-white p-3 pr-5 text-slate-900 shadow-xl shadow-indigo-950/25 animate-float xl:-right-10">
        <span className="grid size-10 place-items-center rounded-xl bg-amber-300 text-amber-950"><PlayCircle className="size-5" /></span>
        <div>
          <p className="text-[11px] font-medium text-slate-500">{t('Next lesson')}</p>
          <p className="text-sm font-semibold">{t('Common factors')}</p>
        </div>
      </div>
    </div>
  )
}

function Shell({ children }: { children: ReactNode }) {
  const { t } = useT()
  const points: [typeof Brain, string][] = [
    [Brain, 'Adaptive diagnostics that adjust to each answer'],
    [LineChart, 'Mastery tracked concept by concept over time'],
    [Sparkles, 'An AI tutor that hints, never spoils the test'],
  ]
  return (
    <div className="min-h-dvh bg-page lg:grid lg:grid-cols-[minmax(0,1.1fr)_minmax(0,1fr)]">
      {/* Brand panel (desktop) */}
      <div className="relative hidden overflow-hidden bg-gradient-to-br from-brand-700 via-brand-600 to-violet-700 p-12 text-white lg:flex lg:flex-col xl:p-14">
        <div className="bg-dots absolute inset-0 [mask-image:radial-gradient(ellipse_at_top_left,black_20%,transparent_70%)]" />
        <div className="absolute -right-32 -top-32 size-[30rem] rounded-full bg-white/10 blur-3xl" />
        <div className="absolute -bottom-40 -left-24 size-[28rem] rounded-full bg-violet-400/25 blur-3xl" />
        <div className="relative"><BrandMark large /></div>
        <div className="relative flex flex-1 items-center py-12"><ProductPreview /></div>
        <div className="relative max-w-lg">
          <h1 className="text-4xl font-bold leading-[1.1] tracking-tight xl:text-[2.75rem]">{t('Find the gap.')}<br />{t('Fix the gap.')}<br /><span className="text-amber-200">{t('Prove the progress.')}</span></h1>
          <p className="mt-4 text-lg leading-relaxed text-white/80">{t('AI diagnostics that trace every mistake to its root concept, then build a personal recovery path.')}</p>
          <ul className="mt-8 space-y-3 text-sm">
            {points.map(([Icon, text]) => (
              <li key={text} className="flex items-center gap-3">
                <span className="grid size-8 shrink-0 place-items-center rounded-lg bg-white/15 ring-1 ring-inset ring-white/20"><Icon className="size-4" /></span>
                {t(text)}
              </li>
            ))}
          </ul>
        </div>
      </div>

      {/* Form side */}
      <div className="relative flex min-h-dvh flex-col">
        {/* Brand band (phones and tablets) */}
        <div className="relative overflow-hidden bg-gradient-to-br from-brand-700 via-brand-600 to-violet-700 px-5 pb-20 pt-[max(1.25rem,env(safe-area-inset-top))] text-white sm:px-8 lg:hidden">
          <div className="bg-dots absolute inset-0 opacity-70" />
          <div className="absolute -right-20 -top-24 size-72 rounded-full bg-white/10 blur-3xl" />
          <div className="relative flex items-center justify-between gap-3"><BrandMark /><LanguageToggle onDark /></div>
          <p className="relative mt-8 max-w-md text-[1.65rem] font-bold leading-tight tracking-tight sm:text-3xl">{t('Find the gap.')} {t('Fix the gap.')} <span className="text-amber-200">{t('Prove the progress.')}</span></p>
        </div>
        <div className="absolute right-8 top-8 hidden lg:block"><LanguageToggle /></div>
        <div className="flex flex-1 justify-center px-4 pb-10 sm:px-6 lg:items-center lg:px-12 lg:py-16">
          <div className="-mt-12 h-fit w-full max-w-md rounded-3xl border border-line bg-surface p-6 shadow-raised animate-fade-up sm:p-8 lg:mt-0 lg:max-w-[26rem] lg:border-0 lg:bg-transparent lg:p-0 lg:shadow-none">{children}</div>
        </div>
      </div>
    </div>
  )
}

/** Big tappable choices (who is signing in / which account to make), with a tick on the chosen one. */
function ChoiceTile({ active, onClick, icon: Icon, label, disabled, compact }: { active: boolean; onClick: () => void; icon: typeof Brain; label: string; disabled?: boolean; compact?: boolean }) {
  return (
    <button type="button" role="tab" aria-selected={active} disabled={disabled} onClick={onClick}
      className={cn('relative flex items-center justify-center rounded-2xl border-2 text-xs font-semibold transition disabled:opacity-40',
        compact ? 'min-h-12 gap-2 px-3 text-sm' : 'min-h-[4.5rem] flex-col gap-1.5 px-1 py-2.5',
        active ? 'border-brand-500 bg-brand-50 text-brand-700 shadow-sm shadow-brand-500/10 dark:bg-brand-500/15 dark:text-brand-100' : 'border-line text-muted hover:border-brand-500/40 hover:text-ink')}>
      {active && <span className="absolute -right-1.5 -top-1.5 grid size-5 place-items-center rounded-full bg-brand-600 text-white ring-2 ring-surface"><Check className="size-3" strokeWidth={3} /></span>}
      <Icon className={cn('size-5', active && 'text-brand-600 dark:text-brand-300')} />
      {label}
    </button>
  )
}

const linkClass = 'font-semibold text-brand-700 hover:underline dark:text-brand-300'

// Who is signing in. Picking a tab never signs anyone in: the email (or login ID) and password are always needed.
const ROLES = [
  { role: 'STUDENT', label: 'Student', icon: GraduationCap },
  { role: 'TEACHER', label: 'Teacher', icon: UserRound },
  { role: 'PARENT', label: 'Parent', icon: Users },
  { role: 'ADMIN', label: 'Admin', icon: ShieldCheck },
] as const
type LoginRole = (typeof ROLES)[number]['role']
const ROLE_KEY = 'predictara-login-role'

export function LoginPage({ superAdmin = false }: { superAdmin?: boolean }) {
  const { login } = useAuth()
  const { t } = useT()
  const navigate = useNavigate()
  const [role, setRole] = useState<LoginRole>(() => (ROLES.find((r) => r.role === localStorage.getItem(ROLE_KEY))?.role ?? 'STUDENT'))
  const emailBox = useRef<HTMLInputElement>(null)
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const config = useApi<AuthConfig>(superAdmin ? null : '/auth/config').data
  const roleLabel = superAdmin ? t('Super Admin') : t(ROLES.find((r) => r.role === role)!.label.toLowerCase())

  async function onSubmit(e: FormEvent) {
    e.preventDefault()
    setBusy(true)
    setError(null)
    try {
      const u = await login(email, password, superAdmin ? 'SUPER_ADMIN' : role)
      if (!superAdmin) localStorage.setItem(ROLE_KEY, role)
      navigate(HOME_BY_ROLE[u.role] ?? '/')
    } catch (err) {
      if (err instanceof ApiError && err.status === 403) {
        setError(superAdmin
          ? t('This account cannot access Super Admin. Go back and choose your role.')
          : t('This account is not a {role} account. Choose the right tab above and sign in again.', { role: roleLabel }))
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
      {superAdmin && (
        <Link to="/login" className={cn(linkClass, 'mb-2 inline-flex min-h-11 items-center gap-2 text-sm')}>
          <ArrowLeft aria-hidden className="size-4" />{t('Back to all roles')}
        </Link>
      )}
      <h2 className="text-2xl font-bold tracking-tight sm:text-[1.75rem]">{t(superAdmin ? 'Super Admin login' : 'Welcome back')}</h2>
      {superAdmin ? (
        <>
          <p className="mt-1 text-sm text-muted">{t('For platform owners who manage all schools.')}</p>
          <Link to="/owner-setup" className={cn(linkClass, 'mt-2 inline-flex min-h-11 items-center gap-2 text-sm')}>
            <KeyRound aria-hidden className="size-4" />{t('First-time setup')}<ArrowRight aria-hidden className="size-4" />
          </Link>
        </>
      ) : (
        <>
          <p className="mt-1 text-sm text-muted">{t('Who is signing in?')}</p>
          <div className="mt-4 grid grid-cols-4 gap-2" role="tablist" aria-label={t('Who is signing in?')}>
            {ROLES.map(({ role: r, label, icon }) => (
              <ChoiceTile key={r} active={role === r} icon={icon} label={t(label)} onClick={() => { setRole(r); setError(null); emailBox.current?.focus() }} />
            ))}
          </div>
          <Link to="/super-admin/login" className="mt-3 flex min-h-12 items-center gap-2.5 rounded-xl border border-brand-200 bg-brand-50 px-4 py-2 text-sm font-semibold text-brand-800 transition hover:bg-brand-100 dark:border-brand-400/30 dark:bg-brand-500/10 dark:text-brand-200 dark:hover:bg-brand-500/20">
            <KeyRound aria-hidden className="size-5 shrink-0" />{t('Super Admin login')}
            <ArrowRight aria-hidden className="ml-auto size-4 shrink-0" />
          </Link>
        </>
      )}
      <form onSubmit={onSubmit} className="mt-6 space-y-4">
        {/* Students added from a school list sign in with a login ID such as aarav.s4821, not an email. */}
        <Input ref={emailBox} label={!superAdmin && role === 'STUDENT' ? t('Email or login ID') : t('Email')} type="text" inputMode="email" autoCapitalize="none" autoCorrect="off" spellCheck={false} autoComplete="username" required value={email} onChange={(e) => setEmail(e.target.value)} />
        <PasswordInput label={t('Password')} autoComplete="current-password" required value={password} onChange={(e) => setPassword(e.target.value)} />
        {error && <Alert tone="error">{error}</Alert>}
        <Button type="submit" className="w-full" size="lg" loading={busy}>{t('Sign in as {role}', { role: roleLabel })}</Button>
      </form>
      {!superAdmin && <div className="mt-6 space-y-1.5 border-t border-line pt-5 text-center text-sm text-muted">
        {config?.self_registration !== false && <p>{t('New here?')} <Link to="/register" className={linkClass}>{t('Create a student account')}</Link></p>}
        <p>{t('Parent with a family code?')} <Link to="/register?as=parent" className={linkClass}>{t('Sign up as a parent')}</Link></p>
      </div>}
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
      <h2 className="text-2xl font-bold tracking-tight sm:text-[1.75rem]">{t('Create your account')}</h2>
      <div className="mt-4 grid grid-cols-2 gap-2" role="tablist">
        {([['student', GraduationCap, "I'm a student"], ['parent', Users, "I'm a parent"]] as const).map(([who, icon, label]) => (
          <ChoiceTile key={who} compact active={(who === 'parent') === asParent} disabled={who === 'student' && !studentsAllowed} icon={icon} label={t(label)}
            onClick={() => setParams(who === 'parent' ? { as: 'parent' } : {})} />
        ))}
      </div>
      {asParent ? <ParentForm /> : <StudentForm schoolCodeRequired={Boolean(config?.school_code_required)} />}
      <p className="mt-6 border-t border-line pt-5 text-center text-sm text-muted">
        {t('Already have an account?')} <Link to="/login" className={linkClass}>{t('Sign in')}</Link>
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
      <PasswordInput label={t('Password')} autoComplete="new-password" minLength={8} required hint={t('At least 8 characters. A short phrase works well.')} value={form.password} onChange={(e) => setForm({ ...form, password: e.target.value })} />
      <div className="grid grid-cols-1 gap-4 min-[380px]:grid-cols-2 min-[380px]:gap-3">
        <Select label={t('Grade')} value={form.grade_level} onChange={(e) => setForm({ ...form, grade_level: Number(e.target.value) })}>
          {CLASS_LEVELS.map((g) => <option key={g} value={g}>{t('Grade {n}', { n: g })}</option>)}
        </Select>
        <Input label={t('School code')} placeholder={schoolCodeRequired ? t('From your teacher') : t('Optional')} required={schoolCodeRequired} value={form.school_code} onChange={(e) => setForm({ ...form, school_code: e.target.value })} />
      </div>
      {error && <Alert tone="error">{error}</Alert>}
      <Button type="submit" className="w-full" size="lg" loading={busy}>{t('Create account')}</Button>
      <p className="text-center text-xs text-muted">{t('Teachers are added by your school admin.')}</p>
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
        <p className="text-sm leading-relaxed text-muted">{t("Your child's family code links your account to them. Your child can find it under Me > For my parents, or ask their teacher.")}</p>
        <Input label={t('Family code')} placeholder="ABCD-EFGH" autoCapitalize="characters" autoComplete="off" spellCheck={false} maxLength={20} className="font-mono uppercase tracking-widest" required value={code} onChange={(e) => setCode(e.target.value)} autoFocus />
        {error && <Alert tone="error">{error}</Alert>}
        <Button type="submit" className="w-full" size="lg" loading={busy} disabled={code.replace(/[^a-z0-9]/gi, '').length < 8}>{t('Check the code')}</Button>
      </form>
    )
  }

  return (
    <form onSubmit={onSubmit} className="mt-5 space-y-4">
      <div className="flex items-center gap-3 rounded-xl border border-emerald-500/30 bg-emerald-50/80 p-3 text-sm dark:bg-emerald-500/10">
        <CheckCircle2 className="size-5 shrink-0 text-[var(--status-good)]" />
        <span className="flex-1">{t('You will be linked to {name}.', { name: child })}</span>
        <button type="button" className="text-xs font-semibold text-brand-700 hover:underline dark:text-brand-300" onClick={() => { setChild(null); setError(null) }}>{t('Change code')}</button>
      </div>
      <Input label={t('Your full name')} required value={form.full_name} onChange={(e) => setForm({ ...form, full_name: e.target.value })} autoFocus />
      <Input label={t('Email')} type="email" autoComplete="email" required value={form.email} onChange={(e) => setForm({ ...form, email: e.target.value })} />
      <PasswordInput label={t('Password')} autoComplete="new-password" minLength={8} required hint={t('At least 8 characters. A short phrase works well.')} value={form.password} onChange={(e) => setForm({ ...form, password: e.target.value })} />
      {error && <Alert tone="error">{error}</Alert>}
      <Button type="submit" className="w-full" size="lg" loading={busy}>{t('Create parent account')}</Button>
      <p className="text-center text-xs text-muted">{t('Another child? Add them after signing in, with their own family code.')}</p>
    </form>
  )
}
