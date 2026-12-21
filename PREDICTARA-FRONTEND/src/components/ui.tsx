import {
  AlertOctagon,
  AlertTriangle,
  CheckCircle2,
  ChevronDown,
  CircleDashed,
  CircleDot,
  Eye,
  EyeOff,
  Info,
  Loader2,
  ShieldAlert,
  X,
  type LucideIcon,
} from 'lucide-react'
import { lazy, Suspense, useEffect, useId, useRef, useState, type ButtonHTMLAttributes, type InputHTMLAttributes, type ReactNode, type SelectHTMLAttributes } from 'react'
import { createPortal } from 'react-dom'
import { cn } from '../lib/cn'
import { useT } from '../lib/i18n'

// The Markdown renderer is only needed for AI-written text, so it is not part of the first download.
const ReactMarkdown = lazy(() => import('react-markdown'))

// -------------------------------------------------------------
// Layout primitives
// -------------------------------------------------------------
/** min-w-0 keeps a long line inside a card from stretching the grid or flex row the card sits in. */
export function Card({ className, children, ...rest }: { className?: string; children: ReactNode } & React.HTMLAttributes<HTMLDivElement>) {
  return (
    <div className={cn('min-w-0 rounded-2xl border border-line bg-surface shadow-card', className)} {...rest}>
      {children}
    </div>
  )
}

/** The filters above a dashboard: two to a row on phones, one row on wider screens. Give a wide filter className="col-span-2 sm:w-64". */
export function FilterBar({ children, className }: { children: ReactNode; className?: string }) {
  return <div className={cn('mb-6 grid grid-cols-2 items-end gap-3 sm:flex sm:flex-wrap', className)}>{children}</div>
}

export function CardHeader({ title, subtitle, action, icon: Icon }: { title: ReactNode; subtitle?: ReactNode; action?: ReactNode; icon?: LucideIcon }) {
  return (
    <div className="flex flex-wrap items-start justify-between gap-x-4 gap-y-3 px-5 pt-5">
      {/* basis-64: on a narrow card the action drops below the title instead of squeezing it. */}
      <div className="flex min-w-0 flex-1 basis-64 items-start gap-3">
        {Icon && <IconChip icon={Icon} />}
        <div className="min-w-0">
          <h3 className="font-semibold leading-snug">{title}</h3>
          {subtitle && <p className="mt-0.5 text-sm text-muted">{subtitle}</p>}
        </div>
      </div>
      {action && <div className="max-w-full shrink-0">{action}</div>}
    </div>
  )
}

const CHIP_TONES = {
  brand: 'bg-brand-50 text-brand-600 ring-brand-500/10 dark:bg-brand-500/15 dark:text-brand-300',
  violet: 'bg-violet-50 text-violet-600 ring-violet-500/10 dark:bg-violet-500/15 dark:text-violet-300',
  aqua: 'bg-emerald-50 text-emerald-600 ring-emerald-500/10 dark:bg-emerald-500/15 dark:text-emerald-300',
  orange: 'bg-orange-50 text-orange-600 ring-orange-500/10 dark:bg-orange-500/15 dark:text-orange-300',
  amber: 'bg-amber-50 text-amber-600 ring-amber-500/15 dark:bg-amber-500/15 dark:text-amber-300',
  rose: 'bg-rose-50 text-rose-600 ring-rose-500/10 dark:bg-rose-500/15 dark:text-rose-300',
}
export type ChipTone = keyof typeof CHIP_TONES

/** A small rounded square holding an icon, tinted by tone. */
export function IconChip({ icon: Icon, tone = 'brand', size = 'md', className }: { icon: LucideIcon; tone?: ChipTone; size?: 'sm' | 'md' | 'lg'; className?: string }) {
  return (
    <span className={cn('grid shrink-0 place-items-center ring-1 ring-inset', size === 'sm' ? 'size-8 rounded-lg' : size === 'lg' ? 'size-12 rounded-2xl' : 'size-9 rounded-xl', CHIP_TONES[tone], className)} aria-hidden>
      <Icon className={size === 'lg' ? 'size-6' : size === 'sm' ? 'size-4' : 'size-[18px]'} />
    </span>
  )
}

export function PageHeader({ title, subtitle, action, eyebrow }: { title: ReactNode; subtitle?: ReactNode; action?: ReactNode; eyebrow?: ReactNode }) {
  return (
    <div className="mb-6 flex flex-col gap-4 animate-fade-up sm:mb-8 sm:flex-row sm:flex-wrap sm:items-end sm:justify-between">
      <div className="min-w-0">
        {eyebrow && <p className="mb-1.5 text-xs font-semibold uppercase tracking-[0.08em] text-brand-700 dark:text-brand-300">{eyebrow}</p>}
        <h1 className="text-[1.625rem] font-bold leading-tight tracking-tight sm:text-3xl">{title}</h1>
        {subtitle && <p className="mt-1.5 max-w-2xl text-[15px] leading-relaxed text-muted">{subtitle}</p>}
      </div>
      {action && <div className="flex flex-wrap items-center gap-2">{action}</div>}
    </div>
  )
}

// -------------------------------------------------------------
// Controls
// -------------------------------------------------------------
type Variant = 'primary' | 'secondary' | 'soft' | 'ghost' | 'danger' | 'accent'
const VARIANTS: Record<Variant, string> = {
  primary: 'bg-brand-600 text-white shadow-[0_1px_2px_rgb(15_23_42/0.14),inset_0_1px_0_rgb(255_255_255/0.14)] hover:bg-brand-700 active:bg-brand-800',
  secondary: 'bg-surface text-ink border border-line-strong shadow-card hover:bg-surface-2 active:bg-surface-3',
  soft: 'bg-brand-50 text-brand-700 hover:bg-brand-100 dark:bg-brand-500/15 dark:text-brand-200 dark:hover:bg-brand-500/25',
  ghost: 'hover:bg-surface-3 active:bg-surface-3',
  danger: 'bg-red-600 text-white shadow-sm hover:bg-red-700 active:bg-red-800',
  // The warm call-to-action used on coloured hero panels.
  accent: 'bg-amber-300 text-amber-950 shadow-md shadow-amber-900/15 hover:bg-amber-200 active:bg-amber-300',
}
const SIZES = {
  sm: { text: 'min-h-9 px-3 text-[13px] rounded-lg', square: 'size-9 rounded-lg' },
  md: { text: 'min-h-10 px-4 text-sm rounded-xl', square: 'size-10 rounded-xl' },
  lg: { text: 'min-h-12 px-5 text-[15px] rounded-xl', square: 'size-12 rounded-xl' },
}

export function Button({
  variant = 'primary',
  size = 'md',
  loading,
  icon: Icon,
  className,
  children,
  type = 'button',
  ...rest
}: ButtonHTMLAttributes<HTMLButtonElement> & { variant?: Variant; size?: 'sm' | 'md' | 'lg'; loading?: boolean; icon?: LucideIcon }) {
  const iconOnly = children == null || children === false
  return (
    <button
      type={type}
      className={cn(
        'inline-flex select-none items-center justify-center gap-2 font-semibold transition-[background-color,border-color,color,box-shadow,transform,opacity] duration-150 active:scale-[0.98] disabled:pointer-events-none disabled:opacity-55',
        iconOnly ? SIZES[size].square : SIZES[size].text,
        VARIANTS[variant],
        className,
      )}
      {...rest}
      // After the spread, so a caller's disabled={false} cannot re-enable the button while it is busy.
      disabled={loading || rest.disabled}
      aria-busy={loading || undefined}
    >
      {loading ? <Loader2 className="size-4 shrink-0 animate-spin" /> : Icon ? <Icon className="size-4 shrink-0" /> : null}
      {children}
    </button>
  )
}

// 16px text on phones stops iOS zooming into a field; 44px tall fields are easy to tap.
const fieldClass =
  'block w-full min-h-11 rounded-xl border border-line-strong bg-surface px-3.5 py-2 text-base text-ink shadow-[inset_0_1px_1px_rgb(15_23_42/0.03)] outline-none transition placeholder:text-subtle focus:border-brand-500 focus:ring-4 focus:ring-brand-500/15 disabled:cursor-not-allowed disabled:opacity-60 sm:min-h-10 sm:text-sm'

function FieldLabel({ children }: { children: ReactNode }) {
  return <span className="mb-1.5 block text-sm font-medium text-ink">{children}</span>
}
function FieldHint({ children }: { children: ReactNode }) {
  return <span className="mt-1.5 block text-xs text-muted">{children}</span>
}

export function Input({ label, hint, className, ...rest }: InputHTMLAttributes<HTMLInputElement> & { label?: string; hint?: string; ref?: React.Ref<HTMLInputElement> }) {
  return (
    <label className="block">
      {label && <FieldLabel>{label}</FieldLabel>}
      <input className={cn(fieldClass, className)} {...rest} />
      {hint && <FieldHint>{hint}</FieldHint>}
    </label>
  )
}

/** A password field with a show/hide switch. */
export function PasswordInput({ label, hint, className, ...rest }: Omit<InputHTMLAttributes<HTMLInputElement>, 'type'> & { label?: string; hint?: string }) {
  const { t } = useT()
  const [show, setShow] = useState(false)
  return (
    <label className="block">
      {label && <FieldLabel>{label}</FieldLabel>}
      <span className="relative block">
        <input type={show ? 'text' : 'password'} className={cn(fieldClass, 'pr-12', className)} {...rest} />
        <button type="button" onClick={() => setShow((s) => !s)} aria-pressed={show} aria-label={show ? t('Hide password') : t('Show password')}
          className="absolute inset-y-0 right-0 grid w-11 place-items-center rounded-r-xl text-muted transition hover:text-ink">
          {show ? <EyeOff className="size-[18px]" /> : <Eye className="size-[18px]" />}
        </button>
      </span>
      {hint && <FieldHint>{hint}</FieldHint>}
    </label>
  )
}

export function Select({ label, className, children, ...rest }: SelectHTMLAttributes<HTMLSelectElement> & { label?: string }) {
  return (
    <label className="block min-w-0">
      {label && <FieldLabel>{label}</FieldLabel>}
      <span className="relative block">
        <select className={cn(fieldClass, 'appearance-none truncate pr-10', className)} {...rest}>
          {children}
        </select>
        <ChevronDown className="pointer-events-none absolute right-3.5 top-1/2 size-4 -translate-y-1/2 text-muted" aria-hidden />
      </span>
    </label>
  )
}

export function Textarea({ label, className, ...rest }: React.TextareaHTMLAttributes<HTMLTextAreaElement> & { label?: string }) {
  return (
    <label className="block">
      {label && <FieldLabel>{label}</FieldLabel>}
      <textarea className={cn(fieldClass, 'min-h-24 py-2.5 leading-relaxed', className)} {...rest} />
    </label>
  )
}

/** Two to five choices side by side (filters, views). Scrolls sideways on narrow screens instead of wrapping. */
/**
 * A row of mutually exclusive options on a grey track. kind="tabs" (default) when it switches what is shown below;
 * kind="choice" when it picks a value in a form (announced as radio buttons). Arrow keys move between options.
 */
export function Segmented<T extends string | number>({ value, onChange, options, size = 'md', fullWidth, className, label, kind = 'tabs' }: {
  value: T
  onChange: (value: T) => void
  options: { value: T; label: ReactNode; icon?: LucideIcon; count?: number }[]
  size?: 'sm' | 'md'
  fullWidth?: boolean
  className?: string
  label?: string
  kind?: 'tabs' | 'choice'
}) {
  const buttons = useRef<(HTMLButtonElement | null)[]>([])
  const activeIdx = options.findIndex((o) => o.value === value)
  const onKeyDown = (e: React.KeyboardEvent) => {
    const step = e.key === 'ArrowRight' || e.key === 'ArrowDown' ? 1 : e.key === 'ArrowLeft' || e.key === 'ArrowUp' ? -1 : 0
    if (!step || !options.length) return
    e.preventDefault()
    const next = (Math.max(activeIdx, 0) + step + options.length) % options.length
    onChange(options[next].value)
    buttons.current[next]?.focus()
  }
  return (
    <div role={kind === 'tabs' ? 'tablist' : 'radiogroup'} aria-label={label} onKeyDown={onKeyDown} className={cn('no-scrollbar inline-flex max-w-full items-center gap-1 overflow-x-auto rounded-xl bg-surface-3 p-1', fullWidth && 'flex w-full', className)}>
      {options.map((o, i) => {
        const active = o.value === value
        return (
          <button key={String(o.value)} ref={(el) => { buttons.current[i] = el }} type="button"
            role={kind === 'tabs' ? 'tab' : 'radio'}
            {...(kind === 'tabs' ? { 'aria-selected': active } : { 'aria-checked': active })}
            tabIndex={active || (activeIdx < 0 && i === 0) ? 0 : -1}
            onClick={() => onChange(o.value)}
            className={cn(
              'inline-flex shrink-0 items-center justify-center gap-1.5 whitespace-nowrap rounded-lg font-semibold transition',
              size === 'sm' ? 'min-h-8 px-2.5 text-xs' : 'min-h-9 px-3.5 text-sm',
              fullWidth && 'flex-1',
              active ? 'bg-surface text-ink shadow-[0_1px_3px_rgb(15_23_42/0.12)] dark:bg-surface-2' : 'text-muted hover:text-ink',
            )}>
            {o.icon && <o.icon className={size === 'sm' ? 'size-3.5' : 'size-4'} />}
            {o.label}
            {o.count != null && <span className={cn('rounded-full px-1.5 text-[11px] tabular', active ? 'bg-brand-600 text-white' : 'bg-black/[0.06] dark:bg-white/10')}>{o.count}</span>}
          </button>
        )
      })}
    </div>
  )
}

// -------------------------------------------------------------
// Feedback & states
// -------------------------------------------------------------
export function Spinner({ label }: { label?: string }) {
  const { t } = useT()
  return (
    <div className="flex flex-col items-center justify-center gap-3 py-20 text-sm text-muted animate-fade-in" role="status">
      <span className="relative size-9" aria-hidden>
        <span className="absolute inset-0 rounded-full border-[3px] border-brand-500/15" />
        <span className="absolute inset-0 animate-spin rounded-full border-[3px] border-transparent border-t-brand-500" />
      </span>
      {label ?? t('Loading…')}
    </div>
  )
}

/** A grey placeholder bar shown while something loads. */
export function Skeleton({ className }: { className?: string }) {
  return <div className={cn('skeleton h-4', className)} aria-hidden />
}

export function ErrorState({ error, onRetry }: { error: { message: string } | null; onRetry?: () => void }) {
  const { t } = useT()
  if (!error) return null
  return (
    <Card className="flex flex-col gap-3 border-red-500/25 p-4 sm:flex-row sm:items-center sm:justify-between" role="alert">
      <div className="flex items-start gap-3 text-sm">
        <span className="grid size-9 shrink-0 place-items-center rounded-xl bg-red-50 text-[var(--status-critical)] dark:bg-red-500/15"><AlertOctagon className="size-[18px]" /></span>
        <p className="pt-2">{error.message}</p>
      </div>
      {onRetry && (
        <Button variant="secondary" size="sm" onClick={onRetry} className="self-end sm:self-auto">
          {t('Retry')}
        </Button>
      )}
    </Card>
  )
}

const ALERT_TONES = {
  info: { box: 'border-brand-500/20 bg-brand-50/70 dark:bg-brand-500/10', icon: Info, ink: 'text-brand-600 dark:text-brand-300' },
  warning: { box: 'border-amber-500/30 bg-amber-50/80 dark:bg-amber-500/10', icon: AlertTriangle, ink: 'text-amber-600 dark:text-amber-300' },
  error: { box: 'border-red-500/30 bg-red-50/80 dark:bg-red-500/10', icon: AlertOctagon, ink: 'text-red-600 dark:text-red-300' },
  success: { box: 'border-emerald-500/30 bg-emerald-50/80 dark:bg-emerald-500/10', icon: CheckCircle2, ink: 'text-emerald-600 dark:text-emerald-300' },
}

export function Alert({ tone = 'info', icon, children }: { tone?: 'info' | 'warning' | 'error' | 'success'; icon?: LucideIcon | null; children: ReactNode }) {
  const style = ALERT_TONES[tone]
  const Icon = icon === undefined ? style.icon : icon
  return (
    <div className={cn('flex items-start gap-3 rounded-xl border px-4 py-3 text-sm leading-relaxed', style.box)} role={tone === 'error' ? 'alert' : 'status'}>
      {Icon && <Icon className={cn('mt-0.5 size-4 shrink-0', style.ink)} aria-hidden />}
      <div className="min-w-0 flex-1">{children}</div>
    </div>
  )
}

export function EmptyState({ icon: Icon, title, children, action }: { icon: LucideIcon; title: string; children?: ReactNode; action?: ReactNode }) {
  return (
    <div className="flex flex-col items-center px-6 py-12 text-center sm:py-14">
      <span className="relative mb-4">
        <span className="absolute -inset-3 rounded-[26px] bg-gradient-to-br from-brand-500/10 to-violet-500/10 blur-md" aria-hidden />
        <span className="relative grid size-14 place-items-center rounded-2xl bg-gradient-to-br from-brand-50 to-violet-50 text-brand-600 ring-1 ring-inset ring-brand-500/15 dark:from-brand-500/20 dark:to-violet-500/15 dark:text-brand-300">
          <Icon className="size-7" />
        </span>
      </span>
      <p className="text-base font-semibold">{title}</p>
      {children && <p className="mt-1.5 max-w-sm text-sm leading-relaxed text-muted">{children}</p>}
      {action && <div className="mt-5">{action}</div>}
    </div>
  )
}

// -------------------------------------------------------------
// Data display
// -------------------------------------------------------------
/** A labelled number: label, value, then an optional note (a change or a count) underneath. */
export function StatTile({ label, value, sub, icon, tone }: { label: string; value: ReactNode; sub?: ReactNode; icon?: LucideIcon; tone?: 'brand' | 'violet' | 'aqua' | 'orange' }) {
  return (
    <Card className="p-4 sm:p-5">
      <div className="flex items-start justify-between gap-3">
        <p className="pt-1 text-[13px] font-medium leading-snug text-muted sm:text-sm">{label}</p>
        {icon && <IconChip icon={icon} tone={tone ?? 'brand'} size="sm" />}
      </div>
      <p className="mt-2 text-2xl font-bold tracking-tight sm:text-[1.75rem]">{value}</p>
      {sub && <p className="mt-1 text-xs leading-snug text-muted">{sub}</p>}
    </Card>
  )
}

export function ProgressBar({ value, className, color = 'var(--series-1)', label }: { value: number; className?: string; color?: string; label?: string }) {
  const v = Math.max(0, Math.min(1, value))
  return (
    <div
      className={cn('h-2 w-full overflow-hidden rounded-full bg-surface-3', className)}
      role="progressbar"
      aria-valuenow={Math.round(v * 100)}
      aria-valuemin={0}
      aria-valuemax={100}
      aria-label={label}
    >
      <div className="h-full rounded-full transition-[width] duration-700 ease-out" style={{ width: `${v * 100}%`, background: color }} />
    </div>
  )
}

export type StatusKey = 'good' | 'warning' | 'serious' | 'critical' | 'neutral'
const STATUS_STYLE: Record<StatusKey, { color: string; icon: LucideIcon }> = {
  good: { color: 'var(--status-good)', icon: CheckCircle2 },
  warning: { color: 'var(--status-warning)', icon: CircleDot },
  serious: { color: 'var(--status-serious)', icon: AlertTriangle },
  critical: { color: 'var(--status-critical)', icon: ShieldAlert },
  neutral: { color: 'var(--text-secondary)', icon: CircleDashed },
}

/** Status is always icon + label, never colour alone. */
export function StatusBadge({ status, label }: { status: StatusKey; label: string }) {
  const { color, icon: Icon } = STATUS_STYLE[status]
  return (
    <span className="inline-flex items-center gap-1.5 whitespace-nowrap rounded-full border border-line-strong bg-surface px-2.5 py-0.5 text-xs font-medium">
      <Icon className="size-3.5" style={{ color }} aria-hidden />
      {label}
    </span>
  )
}

export const MASTERY_STATUS: Record<string, { status: StatusKey; label: string }> = {
  mastered: { status: 'good', label: 'Mastered' },
  developing: { status: 'warning', label: 'Developing' },
  weak: { status: 'critical', label: 'Needs work' },
  insufficient_evidence: { status: 'neutral', label: 'More evidence needed' },
}

export function MasteryBadge({ status }: { status: string }) {
  const { t } = useT()
  const m = MASTERY_STATUS[status] ?? MASTERY_STATUS.insufficient_evidence
  return <StatusBadge status={m.status} label={t(m.label)} />
}

const RISK: Record<string, StatusKey> = { LOW: 'good', MODERATE: 'warning', HIGH: 'serious', CRITICAL: 'critical' }
export function RiskBadge({ level }: { level?: string | null }) {
  const { t } = useT()
  if (!level) return null
  return <StatusBadge status={RISK[level] ?? 'neutral'} label={t(`${level.charAt(0)}${level.slice(1).toLowerCase()} risk`)} />
}

const PILL_TONES = {
  neutral: 'bg-surface-3 text-muted',
  brand: 'bg-brand-50 text-brand-700 dark:bg-brand-500/15 dark:text-brand-200',
  success: 'bg-emerald-50 text-emerald-700 dark:bg-emerald-500/15 dark:text-emerald-300',
  warning: 'bg-amber-100/80 text-amber-800 dark:bg-amber-500/15 dark:text-amber-200',
  danger: 'bg-red-50 text-red-700 dark:bg-red-500/15 dark:text-red-300',
  info: 'bg-sky-50 text-sky-800 dark:bg-sky-500/15 dark:text-sky-300',
}
export type PillTone = keyof typeof PILL_TONES

export function Pill({ children, className, tone = 'neutral' }: { children: ReactNode; className?: string; tone?: PillTone }) {
  return (
    <span className={cn('inline-flex items-center rounded-full px-2.5 py-0.5 text-xs font-medium', PILL_TONES[tone], className)}>
      {children}
    </span>
  )
}

const AVATAR_TONES = ['from-brand-500 to-violet-600', 'from-sky-500 to-brand-600', 'from-violet-500 to-fuchsia-600', 'from-emerald-500 to-teal-600', 'from-orange-400 to-rose-500', 'from-amber-400 to-orange-500']

/** Initials on a colour picked from the name, so the same person always gets the same colour. */
export function Avatar({ name, size = 'md', className }: { name: string; size?: 'sm' | 'md' | 'lg'; className?: string }) {
  const initials = name.split(/\s+/).filter(Boolean).map((p) => p[0]).slice(0, 2).join('').toUpperCase() || '?'
  let h = 0
  for (let i = 0; i < name.length; i++) h = (h * 31 + name.charCodeAt(i)) >>> 0
  return (
    <span className={cn('grid shrink-0 place-items-center rounded-full bg-gradient-to-br font-semibold text-white', AVATAR_TONES[h % AVATAR_TONES.length],
      size === 'sm' ? 'size-8 text-xs' : size === 'lg' ? 'size-12 text-base' : 'size-10 text-sm', className)} aria-hidden>
      {initials}
    </span>
  )
}

export function Markdown({ children }: { children: string }) {
  return (
    <div className="prose prose-sm max-w-none prose-headings:mb-2 prose-headings:mt-4 prose-p:my-2 prose-ul:my-2">
      <Suspense fallback={<p className="whitespace-pre-wrap">{children}</p>}>
        <ReactMarkdown>{children}</ReactMarkdown>
      </Suspense>
    </div>
  )
}

/** The buttons under a modal's content: stacked full width on phones (the main action on top), in a row on wider screens. */
export function ModalActions({ children, className }: { children: ReactNode; className?: string }) {
  return <div className={cn('mt-6 flex flex-col-reverse gap-2 sm:flex-row sm:justify-end [&>*]:w-full sm:[&>*]:w-auto', className)}>{children}</div>
}

const FOCUSABLE = 'a[href], button:not([disabled]), input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])'

/** A dialog: a sheet that slides up on phones, a centred card on larger screens. Esc or the X closes it. */
export function Modal({ open, onClose, title, children, size = 'md' }: { open: boolean; onClose: () => void; title: ReactNode; children: ReactNode; size?: 'md' | 'lg' | 'xl' }) {
  const { t } = useT()
  const titleId = useId()
  const panel = useRef<HTMLDivElement>(null)
  const close = useRef(onClose)
  useEffect(() => { close.current = onClose }, [onClose])

  useEffect(() => {
    if (!open) return
    const before = document.activeElement as HTMLElement | null
    const overflow = document.body.style.overflow
    document.body.style.overflow = 'hidden'
    // Fields with autoFocus keep their focus; otherwise the dialog itself takes it, for screen readers and Esc.
    const frame = requestAnimationFrame(() => {
      if (!panel.current?.contains(document.activeElement)) panel.current?.focus()
    })
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') { e.stopPropagation(); close.current() }
      if (e.key !== 'Tab' || !panel.current) return
      const items = Array.from(panel.current.querySelectorAll<HTMLElement>(FOCUSABLE)).filter((el) => el.offsetParent !== null)
      if (!items.length) return
      const first = items[0]
      const last = items[items.length - 1]
      if (e.shiftKey && (document.activeElement === first || document.activeElement === panel.current)) { e.preventDefault(); last.focus() }
      else if (!e.shiftKey && document.activeElement === last) { e.preventDefault(); first.focus() }
    }
    document.addEventListener('keydown', onKey)
    return () => {
      cancelAnimationFrame(frame)
      document.removeEventListener('keydown', onKey)
      document.body.style.overflow = overflow
      before?.focus?.()
    }
  }, [open])

  if (!open) return null
  return createPortal(
    <div className="fixed inset-0 z-[70] flex items-end justify-center bg-slate-950/45 backdrop-blur-[2px] animate-fade-in sm:items-center sm:p-6"
      onMouseDown={(e) => { if (e.target === e.currentTarget) onClose() }}>
      <div ref={panel} role="dialog" aria-modal="true" aria-labelledby={titleId} tabIndex={-1}
        className={cn('relative flex max-h-[92dvh] w-full flex-col overflow-hidden rounded-t-[1.75rem] bg-surface shadow-pop outline-none ring-1 ring-line animate-sheet-up sm:rounded-3xl sm:animate-pop',
          size === 'md' && 'sm:max-w-lg', size === 'lg' && 'sm:max-w-2xl', size === 'xl' && 'sm:max-w-4xl')}>
        <span className="absolute left-1/2 top-2 h-1.5 w-10 -translate-x-1/2 rounded-full bg-line-strong sm:hidden" aria-hidden />
        <div className="flex items-start justify-between gap-4 px-5 pt-6 sm:px-6">
          <h2 id={titleId} className="min-w-0 text-lg font-semibold leading-snug">{title}</h2>
          <button type="button" onClick={onClose} className="-mr-2 -mt-1 grid size-9 shrink-0 place-items-center rounded-full text-muted transition hover:bg-surface-3 hover:text-ink" aria-label={t('Close')}>
            <X className="size-5" />
          </button>
        </div>
        <div className="overflow-y-auto overscroll-contain px-5 pb-[max(1.25rem,env(safe-area-inset-bottom))] pt-4 sm:px-6 sm:pb-6">{children}</div>
      </div>
    </div>,
    document.body,
  )
}
