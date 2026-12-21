import clsx from 'clsx'
import {
  BarChart3,
  CalendarRange,
  BookOpenCheck,
  Brain,
  ClipboardCheck,
  GraduationCap,
  Home,
  LayoutDashboard,
  LibraryBig,
  KeyRound,
  HeartHandshake,
  LogOut,
  Menu,
  MessageSquare,
  School,
  Moon,
  Network,
  Repeat2,
  UserRound,
  Sun,
  FileSpreadsheet,
  Users,
  X,
  type LucideIcon,
} from 'lucide-react'
import { Suspense, useEffect, useState, type FormEvent } from 'react'
import { NavLink, Outlet, useLocation } from 'react-router-dom'
import { useAuth } from '../lib/auth'
import { MESSAGES_CHANGED, useTheme } from '../lib/hooks'
import type { Role } from '../lib/types'
import { TutorProvider } from './Tutor'
import { FamilyCodeModal } from './FamilyCode'
import { LanguageToggle } from './LanguageProvider'
import { useT } from '../lib/i18n'
import { ApiError, get, post, tokenStore } from '../lib/api'
import { Alert, Button, Input, Modal, Spinner } from './ui'

const NAV: Record<Role, { to: string; label: string; icon: LucideIcon }[]> = {
  STUDENT: [
    { to: '/student', label: 'Home', icon: Home },
    { to: '/diagnostic/new', label: 'Skill check', icon: Brain },
    { to: '/practice', label: 'Practice', icon: BookOpenCheck },
  ],
  PARENT: [
    { to: '/parent', label: 'My children', icon: Users },
    { to: '/messages', label: 'Messages', icon: MessageSquare },
  ],
  TEACHER: [
    { to: '/teacher', label: 'Review queue', icon: ClipboardCheck },
    { to: '/teacher/followups', label: 'Follow-ups', icon: Repeat2 },
    { to: '/teacher/classes', label: 'Classes', icon: School },
    { to: '/messages', label: 'Messages', icon: MessageSquare },
    { to: '/teacher/analytics', label: 'Class analytics', icon: BarChart3 },
    { to: '/teacher/weekly', label: 'Weekly report', icon: CalendarRange },
    { to: '/teacher/curriculum', label: 'Curriculum graph', icon: Network },
  ],
  ADMIN: [
    { to: '/admin', label: 'Overview', icon: LayoutDashboard },
    { to: '/admin/users', label: 'Users', icon: Users },
    { to: '/admin/import', label: 'Add from Excel', icon: FileSpreadsheet },
    { to: '/teacher', label: 'Review queue', icon: ClipboardCheck },
    { to: '/teacher/followups', label: 'Follow-ups', icon: Repeat2 },
    { to: '/teacher/classes', label: 'Classes', icon: School },
    { to: '/messages', label: 'Messages', icon: MessageSquare },
    { to: '/teacher/analytics', label: 'Class analytics', icon: BarChart3 },
    { to: '/teacher/weekly', label: 'Weekly report', icon: CalendarRange },
    { to: '/teacher/curriculum', label: 'Curriculum graph', icon: LibraryBig },
  ],
}

/** Unread messages for parents and staff: checked on each page change, every 2 minutes, and when a message is read. */
function useUnread(role: Role | undefined, pathname: string) {
  const [count, setCount] = useState(0)
  const watch = role === 'PARENT' || role === 'TEACHER' || role === 'ADMIN'
  useEffect(() => {
    if (!watch) return
    let live = true
    const check = () => get<{ unread: number }>('/messages/unread').then((r) => { if (live) setCount(r.unread) }, () => undefined)
    check()
    const timer = setInterval(check, 120_000)
    window.addEventListener(MESSAGES_CHANGED, check)
    return () => { live = false; clearInterval(timer); window.removeEventListener(MESSAGES_CHANGED, check) }
  }, [watch, pathname])
  return watch ? count : 0
}

function Logo() {
  return (
    <div className="flex items-center gap-2.5">
      <img src="/favicon.svg" alt="" className="size-8" />
      <span className="text-lg font-bold tracking-tight">Predictara</span>
    </div>
  )
}

function ChangePasswordModal({ onClose }: { onClose: () => void }) {
  const { t } = useT()
  const [current, setCurrent] = useState('')
  const [next, setNext] = useState('')
  const [again, setAgain] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [done, setDone] = useState(false)

  async function submit(e: FormEvent) {
    e.preventDefault()
    if (next !== again) return setError(t("The two new passwords don't match."))
    setBusy(true)
    setError(null)
    try {
      const res = await post<{ token?: string }>('/auth/change-password', { current_password: current, new_password: next })
      // Other devices are signed out; this one continues with the fresh token.
      if (res.token) tokenStore.set(res.token)
      setDone(true)
    } catch (err) {
      setError(err instanceof ApiError ? t(err.message) : t('Could not change the password'))
    } finally {
      setBusy(false)
    }
  }

  return (
    <Modal open onClose={onClose} title={t('Change password')}>
      {done ? (
        <div className="space-y-4">
          <Alert tone="success">{t('Password changed. Any other device signed in to this account has been signed out.')}</Alert>
          <div className="flex justify-end"><Button onClick={onClose}>{t('Done')}</Button></div>
        </div>
      ) : (
        <form onSubmit={submit} className="space-y-3">
          <Input label={t('Current password')} type="password" autoComplete="current-password" required value={current} onChange={(e) => setCurrent(e.target.value)} />
          <Input label={t('New password')} type="password" autoComplete="new-password" minLength={8} required value={next} onChange={(e) => setNext(e.target.value)} hint={t('At least 8 characters. A short phrase works well.')} />
          <Input label={t('New password again')} type="password" autoComplete="new-password" minLength={8} required value={again} onChange={(e) => setAgain(e.target.value)} />
          {error && <Alert tone="error">{error}</Alert>}
          <div className="flex justify-end gap-2 pt-2"><Button type="button" variant="secondary" onClick={onClose}>{t('Cancel')}</Button><Button type="submit" loading={busy}>{t('Change password')}</Button></div>
        </form>
      )}
    </Modal>
  )
}

export default function Layout() {
  const { user, logout } = useAuth()
  const { dark, toggle } = useTheme()
  const [mobileOpen, setMobileOpen] = useState(false)
  const [changingPassword, setChangingPassword] = useState(false)
  const [familyCode, setFamilyCode] = useState(false)
  const { t } = useT()
  const { pathname } = useLocation()
  const unread = useUnread(user?.role, pathname)
  if (!user) return null
  const items = NAV[user.role]
  // Students get a bottom bar on phones (hidden during a test, so nothing distracts).
  const bottomBar = user.role === 'STUDENT' && !pathname.startsWith('/test/')
  const initials = user.full_name.split(' ').map((p) => p[0]).slice(0, 2).join('').toUpperCase()

  const sidebar = (
    <nav className="flex h-full flex-col gap-6 p-4" aria-label={t('Main')}>
      <div className="px-2 pt-1"><Logo /></div>
      <ul className="flex flex-col gap-1">
        {items.map(({ to, label, icon: Icon }) => (
          <li key={to}>
            <NavLink
              to={to}
              end={to === '/teacher' || to === '/admin' || to === '/student'}
              onClick={() => setMobileOpen(false)}
              className={({ isActive }) =>
                clsx(
                  'flex items-center gap-3 rounded-xl px-3 py-2 text-sm font-medium transition-colors',
                  isActive
                    ? 'bg-brand-600 text-white shadow-sm shadow-brand-600/30'
                    : 'text-[var(--text-secondary)] hover:bg-black/[0.04] hover:text-[var(--text-primary)] dark:hover:bg-white/[0.06]',
                )
              }
            >
              <Icon className="size-4" /> {t(label)}
              {to === '/messages' && unread > 0 && <span className="ml-auto grid h-5 min-w-5 place-items-center rounded-full bg-brand-600 px-1.5 text-[11px] font-semibold text-white ring-2 ring-[var(--surface-1)]" aria-label={t('{n} unread', { n: unread })}>{unread}</span>}
            </NavLink>
          </li>
        ))}
      </ul>
      <div className="mt-auto space-y-2">
        {user.role === 'STUDENT' && (
          <button onClick={() => { setMobileOpen(false); setFamilyCode(true) }} className="flex w-full items-center gap-3 rounded-xl px-3 py-2 text-sm text-[var(--text-secondary)] hover:bg-black/[0.04] dark:hover:bg-white/[0.06]">
            <HeartHandshake className="size-4" /> {t('For my parents')}
          </button>
        )}
        <LanguageToggle className="mx-3 my-1" />
        <button onClick={toggle} className="flex w-full items-center gap-3 rounded-xl px-3 py-2 text-sm text-[var(--text-secondary)] hover:bg-black/[0.04] dark:hover:bg-white/[0.06]">
          {dark ? <Sun className="size-4" /> : <Moon className="size-4" />} {t(dark ? 'Light mode' : 'Dark mode')}
        </button>
        <div className="flex items-center gap-3 rounded-xl border border-black/[0.06] p-3 dark:border-white/10">
          <span className="grid size-9 shrink-0 place-items-center rounded-full bg-gradient-to-br from-brand-500 to-violet-600 text-sm font-semibold text-white">{initials}</span>
          <div className="min-w-0 flex-1">
            <p className="truncate text-sm font-medium">{user.full_name}</p>
            <p className="flex items-center gap-1 text-xs text-[var(--text-secondary)]">
              <GraduationCap className="size-3" /> {t(user.role.toLowerCase())}
            </p>
          </div>
          <button onClick={() => { setMobileOpen(false); setChangingPassword(true) }} className="rounded-lg p-1.5 text-[var(--text-secondary)] hover:bg-black/5 dark:hover:bg-white/10" aria-label={t('Change password')} title={t('Change password')}>
            <KeyRound className="size-4" />
          </button>
          <button onClick={logout} className="rounded-lg p-1.5 text-[var(--text-secondary)] hover:bg-black/5 dark:hover:bg-white/10" aria-label={t('Sign out')} title={t('Sign out')}>
            <LogOut className="size-4" />
          </button>
        </div>
      </div>
    </nav>
  )

  return (
    <TutorProvider showLauncher={user.role === 'STUDENT' || user.role === 'PARENT'} raised={bottomBar}>
      <div className="flex min-h-screen">
        <aside className="sticky top-0 hidden h-screen w-64 shrink-0 border-r border-black/[0.06] bg-[var(--surface-1)] lg:block dark:border-white/[0.08]">{sidebar}</aside>

        {mobileOpen && (
          <div className="fixed inset-0 z-50 lg:hidden">
            <div className="absolute inset-0 bg-black/40" onClick={() => setMobileOpen(false)} />
            <aside className="absolute inset-y-0 left-0 w-72 bg-[var(--surface-1)]">
              <button className="absolute right-3 top-3 p-2" onClick={() => setMobileOpen(false)} aria-label={t('Close menu')}><X className="size-5" /></button>
              {sidebar}
            </aside>
          </div>
        )}

        <div className="min-w-0 flex-1">
          <header className="sticky top-0 z-30 flex items-center justify-between border-b border-black/[0.06] bg-[var(--surface-1)]/80 px-4 py-3 backdrop-blur lg:hidden dark:border-white/[0.08]">
            <Logo />
            {!bottomBar && <button onClick={() => setMobileOpen(true)} className="relative p-2" aria-label={unread ? t('Open menu ({n} unread messages)', { n: unread }) : t('Open menu')}><Menu className="size-5" />{unread > 0 && <span className="absolute right-1 top-1 size-2.5 rounded-full bg-brand-600" />}</button>}
          </header>
          <main className={clsx('mx-auto max-w-7xl px-4 py-6 sm:px-6 lg:px-10 lg:py-10', bottomBar && 'pb-28')}>
            <Suspense fallback={<Spinner />}>
              <Outlet />
            </Suspense>
          </main>
          {changingPassword && <ChangePasswordModal onClose={() => setChangingPassword(false)} />}
          {familyCode && <FamilyCodeModal studentId={user.id} onClose={() => setFamilyCode(false)} />}
        </div>

        {bottomBar && (
          <nav className="fixed inset-x-0 bottom-0 z-40 border-t border-black/[0.06] bg-[var(--surface-1)]/95 pb-[env(safe-area-inset-bottom)] backdrop-blur lg:hidden dark:border-white/[0.08]" aria-label={t('Main')}>
            <ul className="mx-auto grid max-w-md grid-cols-4">
              {items.map(({ to, label, icon: Icon }) => (
                <li key={to}>
                  <NavLink to={to} end={to === '/student'} className={({ isActive }) => clsx('flex flex-col items-center gap-0.5 py-2.5 text-[11px] font-medium', isActive ? 'text-brand-600 dark:text-brand-300' : 'text-[var(--text-secondary)]')}>
                    {({ isActive }) => <><span className={clsx('grid h-7 w-12 place-items-center rounded-full transition', isActive && 'bg-brand-100 dark:bg-brand-500/20')}><Icon className="size-5" /></span>{t(label)}</>}
                  </NavLink>
                </li>
              ))}
              <li>
                <button onClick={() => setMobileOpen(true)} className="flex w-full flex-col items-center gap-0.5 py-2.5 text-[11px] font-medium text-[var(--text-secondary)]">
                  <span className="grid h-7 w-12 place-items-center rounded-full"><UserRound className="size-5" /></span>{t('Me')}
                </button>
              </li>
            </ul>
          </nav>
        )}
      </div>
    </TutorProvider>
  )
}
