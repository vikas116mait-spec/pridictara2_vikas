import {
  BarChart3,
  BookOpenCheck,
  Brain,
  CalendarRange,
  ChevronRight,
  ClipboardCheck,
  FileSpreadsheet,
  HeartHandshake,
  Home,
  KeyRound,
  LayoutDashboard,
  Menu,
  LibraryBig,
  ListChecks,
  LogOut,
  MessageSquare,
  Moon,
  Network,
  Repeat2,
  School,
  Sun,
  UserRound,
  Users,
  type LucideIcon,
} from 'lucide-react'
import { Suspense, useEffect, useState, type FormEvent } from 'react'
import { NavLink, Outlet, useLocation } from 'react-router-dom'
import { useAuth } from '../lib/auth'
import { cn } from '../lib/cn'
import { MESSAGES_CHANGED, useTheme } from '../lib/hooks'
import type { Role } from '../lib/types'
import { TutorProvider, TutorTopBarButton } from './Tutor'
import { FamilyCodeModal } from './FamilyCode'
import { LanguageToggle } from './LanguageProvider'
import { useT } from '../lib/i18n'
import { ApiError, get, post, tokenStore } from '../lib/api'
import { Alert, Avatar, Button, Modal, ModalActions, PasswordInput, Spinner } from './ui'

interface NavItem { to: string; label: string; icon: LucideIcon; tab?: string }
interface NavGroup { label?: string; items: NavItem[] }

// Sidebar groups (desktop). `tab` is the short name used in the phone tab bar.
const NAV: Record<Role, NavGroup[]> = {
  STUDENT: [{
    items: [
      { to: '/student', label: 'Home', icon: Home },
      { to: '/diagnostic/new', label: 'Skill check', icon: Brain },
      { to: '/practice', label: 'Practice', icon: BookOpenCheck },
    ],
  }],
  PARENT: [{
    items: [
      { to: '/parent', label: 'My children', icon: Users },
      { to: '/messages', label: 'Messages', icon: MessageSquare },
    ],
  }],
  TEACHER: [
    { label: 'Teaching', items: [
      { to: '/teacher/today', label: 'Today', icon: Home },
      { to: '/teacher', label: 'Review queue', icon: ClipboardCheck, tab: 'Review' },
      { to: '/teacher/followups', label: 'Follow-ups', icon: Repeat2 },
      { to: '/messages', label: 'Messages', icon: MessageSquare },
    ] },
    { label: 'Classes', items: [
      { to: '/teacher/classes', label: 'Classes', icon: School },
      { to: '/teacher/analytics', label: 'Class analytics', icon: BarChart3 },
      { to: '/teacher/weekly', label: 'Weekly report', icon: CalendarRange },
    ] },
    { label: 'Content', items: [{ to: '/teacher/questions', label: 'Question bank', icon: ListChecks }, { to: '/teacher/curriculum', label: 'Curriculum graph', icon: Network }] },
  ],
  SUPER_ADMIN: [
    { label: 'Platform', items: [
      { to: '/platform', label: 'Schools', icon: School },
      { to: '/teacher/questions', label: 'Global question bank', tab: 'Questions', icon: ListChecks },
      { to: '/teacher/curriculum', label: 'Curriculum graph', tab: 'Curriculum', icon: LibraryBig },
      { to: '/platform/activity', label: 'Activity log', tab: 'Activity', icon: ClipboardCheck },
    ] },
  ],
  ADMIN: [
    { label: 'School', items: [
      { to: '/admin', label: 'Overview', icon: LayoutDashboard },
      { to: '/admin/users', label: 'Users', icon: Users },
      { to: '/admin/import', label: 'Add from Excel', icon: FileSpreadsheet },
    ] },
    { label: 'Teaching', items: [
      { to: '/teacher/today', label: 'Today', icon: Home },
      { to: '/teacher', label: 'Review queue', icon: ClipboardCheck, tab: 'Review' },
      { to: '/teacher/followups', label: 'Follow-ups', icon: Repeat2 },
      { to: '/teacher/classes', label: 'Classes', icon: School },
      { to: '/messages', label: 'Messages', icon: MessageSquare },
    ] },
    { label: 'Insights', items: [
      { to: '/teacher/analytics', label: 'Class analytics', icon: BarChart3 },
      { to: '/teacher/weekly', label: 'Weekly report', icon: CalendarRange },
      { to: '/teacher/questions', label: 'Question bank', icon: ListChecks }, { to: '/teacher/curriculum', label: 'Curriculum graph', icon: LibraryBig },
    ] },
  ],
}

// The phone tab bar shows these (in this order), then "Me" or "More" for everything else.
const TABS: Record<Role, string[]> = {
  STUDENT: ['/student', '/diagnostic/new', '/practice'],
  PARENT: ['/parent', '/messages'],
  TEACHER: ['/teacher/today', '/teacher', '/teacher/classes', '/messages'],
  SUPER_ADMIN: ['/platform', '/teacher/questions', '/teacher/curriculum', '/platform/activity'],
  ADMIN: ['/admin', '/admin/users', '/teacher', '/messages'],
}

const EXACT = new Set(['/platform', '/teacher', '/admin', '/student', '/parent'])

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
      <img src="/favicon.svg" alt="" className="size-8 rounded-[10px] shadow-sm shadow-brand-600/30" />
      <span className="text-[17px] font-bold tracking-tight">Predictara</span>
    </div>
  )
}

function UnreadBadge({ n, label }: { n: number; label: string }) {
  if (n <= 0) return null
  return <span className="grid h-5 min-w-5 place-items-center rounded-full bg-brand-600 px-1.5 text-[11px] font-bold leading-none text-white ring-2 ring-surface" aria-label={label}>{n > 99 ? '99+' : n}</span>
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
        <form onSubmit={submit} className="space-y-4">
          <PasswordInput label={t('Current password')} autoComplete="current-password" required value={current} onChange={(e) => setCurrent(e.target.value)} />
          <PasswordInput label={t('New password')} autoComplete="new-password" minLength={8} required value={next} onChange={(e) => setNext(e.target.value)} hint={t('At least 8 characters. A short phrase works well.')} />
          <PasswordInput label={t('New password again')} autoComplete="new-password" minLength={8} required value={again} onChange={(e) => setAgain(e.target.value)} />
          {error && <Alert tone="error">{error}</Alert>}
          <ModalActions className="mt-2"><Button type="button" variant="secondary" onClick={onClose}>{t('Cancel')}</Button><Button type="submit" loading={busy}>{t('Change password')}</Button></ModalActions>
        </form>
      )}
    </Modal>
  )
}

export default function Layout() {
  const { user, logout } = useAuth()
  const { dark, toggle } = useTheme()
  // The phone menu remembers the page it was opened on, so going to another page closes it (no effect needed).
  const [sheetPath, setSheetPath] = useState<string | null>(null)
  const [changingPassword, setChangingPassword] = useState(false)
  const [familyCode, setFamilyCode] = useState(false)
  const { t } = useT()
  const { pathname } = useLocation()
  const unread = useUnread(user?.role, pathname)
  const sheetOpen = sheetPath === pathname
  const setSheetOpen = (open: boolean) => setSheetPath(open ? pathname : null)
  if (!user) return null

  const groups = NAV[user.role]
  const all = groups.flatMap((g) => g.items)
  const tabs = TABS[user.role].map((to) => all.find((i) => i.to === to)!).filter(Boolean)
  const rest = all.filter((i) => !TABS[user.role].includes(i.to))
  // No tab bar during a test, so nothing distracts and nothing covers the answer buttons.
  const inTest = pathname.startsWith('/test/')
  const isStaff = user.role === 'SUPER_ADMIN' || user.role === 'TEACHER' || user.role === 'ADMIN'
  const roleLabel = user.role === 'SUPER_ADMIN' ? 'Super Admin' : t(user.role.toLowerCase())
  const unreadLabel = t('{n} unread', { n: unread })
  const openSheetAction = (fn: () => void) => () => { setSheetOpen(false); fn() }

  const navLink = (item: NavItem) => (
    <NavLink
      key={item.to}
      to={item.to}
      end={EXACT.has(item.to)}
      className={({ isActive }) => cn(
        'group flex items-center gap-3 rounded-xl px-3 py-2.5 text-sm font-medium transition-colors',
        isActive ? 'bg-brand-50 text-brand-700 dark:bg-brand-500/15 dark:text-brand-100' : 'text-muted hover:bg-surface-3 hover:text-ink',
      )}
    >
      {({ isActive }) => (
        <>
          <item.icon className={cn('size-[18px] shrink-0 transition-colors', isActive ? 'text-brand-600 dark:text-brand-300' : 'text-subtle group-hover:text-ink')} />
          <span className="min-w-0 flex-1 truncate">{t(item.label)}</span>
          {item.to === '/messages' && <UnreadBadge n={unread} label={unreadLabel} />}
        </>
      )}
    </NavLink>
  )

  return (
    <TutorProvider showLauncher={user.role === 'STUDENT' || user.role === 'PARENT'}>
      <a href="#main" className="sr-only z-[80] rounded-lg bg-brand-600 px-4 py-2 text-sm font-semibold text-white focus:not-sr-only focus:fixed focus:left-4 focus:top-4">{t('Skip to content')}</a>
      <div className="flex min-h-dvh">
        {/* Desktop sidebar */}
        <aside className="sticky top-0 hidden h-dvh w-[17rem] shrink-0 flex-col border-r border-line bg-surface lg:flex">
          <div className="flex h-16 shrink-0 items-center px-5"><Logo /></div>
          <nav className="flex-1 overflow-y-auto px-3 pb-4" aria-label={t('Main')}>
            {groups.map((g, gi) => (
              <div key={g.label ?? gi} className={cn(gi > 0 && 'mt-5')}>
                {g.label && <p className="px-3 pb-1.5 text-[11px] font-semibold uppercase tracking-[0.08em] text-subtle">{t(g.label)}</p>}
                <ul className="space-y-0.5">{g.items.map((i) => <li key={i.to}>{navLink(i)}</li>)}</ul>
              </div>
            ))}
          </nav>
          <div className="space-y-2 border-t border-line p-3">
            {user.role === 'STUDENT' && (
              <button onClick={() => setFamilyCode(true)} className="flex w-full items-center gap-3 rounded-xl px-3 py-2 text-sm font-medium text-muted transition hover:bg-surface-3 hover:text-ink">
                <HeartHandshake className="size-[18px]" /> {t('For my parents')}
              </button>
            )}
            <div className="flex items-center gap-2 px-1">
              <LanguageToggle />
              <button onClick={toggle} className="ml-auto grid size-9 place-items-center rounded-xl text-muted transition hover:bg-surface-3 hover:text-ink" aria-label={t(dark ? 'Light mode' : 'Dark mode')} title={t(dark ? 'Light mode' : 'Dark mode')}>
                {dark ? <Sun className="size-[18px]" /> : <Moon className="size-[18px]" />}
              </button>
            </div>
            <div className="flex items-center gap-3 rounded-2xl bg-surface-2 p-2.5 ring-1 ring-inset ring-line">
              <Avatar name={user.full_name} size="sm" />
              <div className="min-w-0 flex-1">
                <p className="truncate text-sm font-semibold">{user.full_name}</p>
                <p className="truncate text-xs capitalize text-muted">{roleLabel}</p>
              </div>
              <button onClick={() => setChangingPassword(true)} className="grid size-8 place-items-center rounded-lg text-muted transition hover:bg-surface-3 hover:text-ink" aria-label={t('Change password')} title={t('Change password')}>
                <KeyRound className="size-4" />
              </button>
              <button onClick={logout} className="grid size-8 place-items-center rounded-lg text-muted transition hover:bg-surface-3 hover:text-ink" aria-label={t('Sign out')} title={t('Sign out')}>
                <LogOut className="size-4" />
              </button>
            </div>
          </div>
        </aside>

        <div className="app-glow flex min-w-0 flex-1 flex-col">
          {/* Phone and tablet top bar */}
          <header className="sticky top-0 z-30 flex h-14 items-center justify-between border-b border-line bg-surface/85 px-4 backdrop-blur-xl sm:px-6 lg:hidden">
            <Logo />
            <div className="flex items-center gap-1.5">
              <TutorTopBarButton />
              <button onClick={toggle} className="grid size-10 place-items-center rounded-xl text-muted transition hover:bg-surface-3 hover:text-ink" aria-label={t(dark ? 'Light mode' : 'Dark mode')}>
                {dark ? <Sun className="size-5" /> : <Moon className="size-5" />}
              </button>
            </div>
          </header>
          <main id="main" tabIndex={-1} className={cn('mx-auto w-full max-w-7xl flex-1 px-4 pt-5 outline-none sm:px-6 sm:pt-7 lg:px-10 lg:pb-14 lg:pt-10', inTest ? 'pb-10' : 'pb-28')}>
            <Suspense fallback={<Spinner />}>
              <Outlet />
            </Suspense>
          </main>
        </div>

        {/* Phone and tablet tab bar */}
        {!inTest && (
          <nav className="fixed inset-x-0 bottom-0 z-40 border-t border-line bg-surface/90 pb-[env(safe-area-inset-bottom)] backdrop-blur-xl lg:hidden" aria-label={t('Main')}>
            <ul className="mx-auto flex max-w-xl">
              {tabs.map((item) => (
                <li key={item.to} className="min-w-0 flex-1">
                  <NavLink to={item.to} end={EXACT.has(item.to)} className={({ isActive }) => cn('flex flex-col items-center gap-0.5 px-1 pb-1.5 pt-2 text-[11px] font-semibold transition-colors', isActive ? 'text-brand-700 dark:text-brand-200' : 'text-muted')}>
                    {({ isActive }) => (
                      <>
                        <span className={cn('relative grid h-8 w-14 place-items-center rounded-full transition-colors', isActive && 'bg-brand-100 dark:bg-brand-500/20')}>
                          <item.icon className="size-5" />
                          {item.to === '/messages' && unread > 0 && <span className="absolute right-2.5 top-0.5 size-2.5 rounded-full bg-brand-600 ring-2 ring-surface" aria-label={unreadLabel} />}
                        </span>
                        <span className="max-w-full truncate">{t(item.tab ?? item.label)}</span>
                      </>
                    )}
                  </NavLink>
                </li>
              ))}
              <li className="min-w-0 flex-1">
                <button onClick={() => setSheetOpen(true)} aria-haspopup="dialog" aria-expanded={sheetOpen} className="flex w-full flex-col items-center gap-0.5 px-1 pb-1.5 pt-2 text-[11px] font-semibold text-muted">
                  <span className={cn('grid h-8 w-14 place-items-center rounded-full transition-colors', sheetOpen && 'bg-brand-100 text-brand-700 dark:bg-brand-500/20 dark:text-brand-200')}>
                    {isStaff ? <Menu className="size-5" /> : <UserRound className="size-5" />}
                  </span>
                  {isStaff ? t('More') : t('Me')}
                </button>
              </li>
            </ul>
          </nav>
        )}

        <Modal open={sheetOpen} onClose={() => setSheetOpen(false)} title={
          <span className="flex items-center gap-3">
            <Avatar name={user.full_name} />
            <span className="min-w-0">
              <span className="block truncate">{user.full_name}</span>
              <span className="block text-xs font-medium capitalize text-muted">{roleLabel}</span>
            </span>
          </span>
        }>
          <div className="space-y-5">
            {rest.length > 0 && (
              <ul className="grid grid-cols-2 gap-2">
                {rest.map((item) => (
                  <li key={item.to}>
                    <NavLink to={item.to} end={EXACT.has(item.to)} className={({ isActive }) => cn('flex min-h-[4.5rem] flex-col justify-between gap-2 rounded-2xl border p-3 text-sm font-semibold transition', isActive ? 'border-brand-500/40 bg-brand-50 text-brand-700 dark:bg-brand-500/15 dark:text-brand-100' : 'border-line bg-surface-2 hover:border-line-strong')}>
                      <item.icon className="size-5 text-brand-600 dark:text-brand-300" />
                      <span className="leading-tight">{t(item.label)}</span>
                    </NavLink>
                  </li>
                ))}
              </ul>
            )}
            <div className="divide-y divide-line overflow-hidden rounded-2xl border border-line">
              {user.role === 'STUDENT' && (
                <SheetRow icon={HeartHandshake} label={t('For my parents')} onClick={openSheetAction(() => setFamilyCode(true))} />
              )}
              {(user.role === 'STUDENT' || user.role === 'PARENT') && (
                <div className="flex items-center justify-between gap-3 px-4 py-3">
                  <span className="text-sm font-medium">{t('Language')}</span>
                  <LanguageToggle />
                </div>
              )}
              <SheetRow icon={dark ? Sun : Moon} label={t(dark ? 'Light mode' : 'Dark mode')} onClick={toggle} />
              <SheetRow icon={KeyRound} label={t('Change password')} onClick={openSheetAction(() => setChangingPassword(true))} />
              <SheetRow icon={LogOut} label={t('Sign out')} onClick={logout} danger />
            </div>
          </div>
        </Modal>

        {changingPassword && <ChangePasswordModal onClose={() => setChangingPassword(false)} />}
        {familyCode && <FamilyCodeModal studentId={user.id} onClose={() => setFamilyCode(false)} />}
      </div>
    </TutorProvider>
  )
}

function SheetRow({ icon: Icon, label, onClick, danger }: { icon: LucideIcon; label: string; onClick: () => void; danger?: boolean }) {
  return (
    <button onClick={onClick} className={cn('flex w-full items-center gap-3 px-4 py-3.5 text-left text-sm font-medium transition hover:bg-surface-2', danger && 'text-red-600 dark:text-red-400')}>
      <Icon className="size-[18px] shrink-0" />
      <span className="flex-1">{label}</span>
      {!danger && <ChevronRight className="size-4 text-subtle" />}
    </button>
  )
}
