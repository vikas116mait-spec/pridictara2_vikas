import clsx from 'clsx'
import {
  AlertOctagon,
  AlertTriangle,
  CheckCircle2,
  CircleDashed,
  CircleDot,
  Loader2,
  ShieldAlert,
  type LucideIcon,
} from 'lucide-react'
import type { ButtonHTMLAttributes, InputHTMLAttributes, ReactNode, SelectHTMLAttributes } from 'react'
import ReactMarkdown from 'react-markdown'
import { useT } from '../lib/i18n'

// -------------------------------------------------------------
// Layout primitives
// -------------------------------------------------------------
export function Card({ className, children, ...rest }: { className?: string; children: ReactNode } & React.HTMLAttributes<HTMLDivElement>) {
  return (
    <div
      className={clsx(
        'rounded-2xl border border-black/[0.06] bg-[var(--surface-1)] shadow-[0_1px_2px_rgba(0,0,0,0.04)] dark:border-white/[0.08]',
        className,
      )}
      {...rest}
    >
      {children}
    </div>
  )
}

export function CardHeader({ title, subtitle, action, icon: Icon }: { title: ReactNode; subtitle?: ReactNode; action?: ReactNode; icon?: LucideIcon }) {
  return (
    <div className="flex items-start justify-between gap-4 px-5 pt-5">
      <div className="flex items-start gap-3">
        {Icon && (
          <span className="mt-0.5 grid size-8 place-items-center rounded-lg bg-brand-50 text-brand-600 dark:bg-brand-900/40 dark:text-brand-300">
            <Icon className="size-4" />
          </span>
        )}
        <div>
          <h3 className="font-semibold">{title}</h3>
          {subtitle && <p className="mt-0.5 text-sm text-[var(--text-secondary)]">{subtitle}</p>}
        </div>
      </div>
      {action}
    </div>
  )
}

export function PageHeader({ title, subtitle, action, eyebrow }: { title: ReactNode; subtitle?: ReactNode; action?: ReactNode; eyebrow?: ReactNode }) {
  return (
    <div className="mb-6 flex flex-wrap items-end justify-between gap-4 animate-fade-up">
      <div>
        {eyebrow && <p className="mb-1 text-xs font-semibold uppercase tracking-wider text-brand-600 dark:text-brand-300">{eyebrow}</p>}
        <h1 className="text-2xl font-bold tracking-tight sm:text-3xl">{title}</h1>
        {subtitle && <p className="mt-1 max-w-2xl text-[var(--text-secondary)]">{subtitle}</p>}
      </div>
      {action}
    </div>
  )
}

// -------------------------------------------------------------
// Controls
// -------------------------------------------------------------
type Variant = 'primary' | 'secondary' | 'ghost' | 'danger'
const VARIANTS: Record<Variant, string> = {
  primary:
    'bg-brand-600 text-white hover:bg-brand-700 shadow-sm shadow-brand-600/20 disabled:bg-brand-600/50',
  secondary:
    'bg-[var(--surface-1)] border border-black/10 hover:bg-black/[0.03] dark:border-white/15 dark:hover:bg-white/[0.06]',
  ghost: 'hover:bg-black/[0.05] dark:hover:bg-white/[0.08]',
  danger: 'bg-red-600 text-white hover:bg-red-700',
}

export function Button({
  variant = 'primary',
  size = 'md',
  loading,
  icon: Icon,
  className,
  children,
  ...rest
}: ButtonHTMLAttributes<HTMLButtonElement> & { variant?: Variant; size?: 'sm' | 'md' | 'lg'; loading?: boolean; icon?: LucideIcon }) {
  return (
    <button
      className={clsx(
        'inline-flex items-center justify-center gap-2 rounded-xl font-medium transition-colors disabled:cursor-not-allowed disabled:opacity-60',
        size === 'sm' && 'px-3 py-1.5 text-sm',
        size === 'md' && 'px-4 py-2 text-sm',
        size === 'lg' && 'px-5 py-3 text-base',
        VARIANTS[variant],
        className,
      )}
      disabled={loading || rest.disabled}
      {...rest}
    >
      {loading ? <Loader2 className="size-4 animate-spin" /> : Icon ? <Icon className="size-4" /> : null}
      {children}
    </button>
  )
}

const fieldClass =
  'w-full rounded-xl border border-black/10 bg-[var(--surface-1)] px-3 py-2 text-sm outline-none transition focus:border-brand-500 focus:ring-2 focus:ring-brand-500/20 dark:border-white/15'

export function Input({ label, hint, className, ...rest }: InputHTMLAttributes<HTMLInputElement> & { label?: string; hint?: string; ref?: React.Ref<HTMLInputElement> }) {
  return (
    <label className="block">
      {label && <span className="mb-1 block text-sm font-medium">{label}</span>}
      <input className={clsx(fieldClass, className)} {...rest} />
      {hint && <span className="mt-1 block text-xs text-[var(--text-secondary)]">{hint}</span>}
    </label>
  )
}

export function Select({ label, className, children, ...rest }: SelectHTMLAttributes<HTMLSelectElement> & { label?: string }) {
  return (
    <label className="block">
      {label && <span className="mb-1 block text-sm font-medium">{label}</span>}
      <select className={clsx(fieldClass, 'pr-8', className)} {...rest}>
        {children}
      </select>
    </label>
  )
}

export function Textarea({ label, className, ...rest }: React.TextareaHTMLAttributes<HTMLTextAreaElement> & { label?: string }) {
  return (
    <label className="block">
      {label && <span className="mb-1 block text-sm font-medium">{label}</span>}
      <textarea className={clsx(fieldClass, 'min-h-24', className)} {...rest} />
    </label>
  )
}

// -------------------------------------------------------------
// Feedback & states
// -------------------------------------------------------------
export function Spinner({ label }: { label?: string }) {
  const { t } = useT()
  return (
    <div className="flex items-center justify-center gap-2 py-16 text-[var(--text-secondary)]" role="status">
      <Loader2 className="size-5 animate-spin" /> {label ?? t('Loading…')}
    </div>
  )
}

export function ErrorState({ error, onRetry }: { error: { message: string } | null; onRetry?: () => void }) {
  const { t } = useT()
  if (!error) return null
  return (
    <Card className="flex items-center justify-between gap-4 border-red-500/30 p-4" role="alert">
      <div className="flex items-center gap-3 text-sm">
        <AlertOctagon className="size-5 text-[var(--status-critical)]" />
        {error.message}
      </div>
      {onRetry && (
        <Button variant="secondary" size="sm" onClick={onRetry}>
          {t('Retry')}
        </Button>
      )}
    </Card>
  )
}

export function Alert({ tone = 'info', children }: { tone?: 'info' | 'warning' | 'error' | 'success'; children: ReactNode }) {
  const map = {
    info: 'border-brand-500/30 bg-brand-50 dark:bg-brand-900/20',
    warning: 'border-amber-500/40 bg-amber-50 dark:bg-amber-500/10',
    error: 'border-red-500/40 bg-red-50 dark:bg-red-500/10',
    success: 'border-emerald-500/40 bg-emerald-50 dark:bg-emerald-500/10',
  }
  return <div className={clsx('rounded-xl border px-4 py-3 text-sm', map[tone])} role={tone === 'error' ? 'alert' : 'status'}>{children}</div>
}

export function EmptyState({ icon: Icon, title, children, action }: { icon: LucideIcon; title: string; children?: ReactNode; action?: ReactNode }) {
  return (
    <div className="flex flex-col items-center px-6 py-12 text-center">
      <span className="mb-3 grid size-12 place-items-center rounded-2xl bg-brand-50 text-brand-600 dark:bg-brand-900/40 dark:text-brand-300">
        <Icon className="size-6" />
      </span>
      <p className="font-semibold">{title}</p>
      {children && <p className="mt-1 max-w-sm text-sm text-[var(--text-secondary)]">{children}</p>}
      {action && <div className="mt-4">{action}</div>}
    </div>
  )
}

// -------------------------------------------------------------
// Data display
// -------------------------------------------------------------
export function StatTile({ label, value, sub, icon: Icon, tone }: { label: string; value: ReactNode; sub?: ReactNode; icon?: LucideIcon; tone?: 'brand' | 'violet' | 'aqua' | 'orange' }) {
  const toneMap = {
    brand: 'from-brand-500/15 text-brand-600 dark:text-brand-300',
    violet: 'from-violet-500/15 text-violet-600 dark:text-violet-300',
    aqua: 'from-emerald-500/15 text-emerald-600 dark:text-emerald-300',
    orange: 'from-orange-500/15 text-orange-600 dark:text-orange-300',
  }
  return (
    <Card className="relative overflow-hidden p-5">
      {Icon && (
        <span className={clsx('absolute -right-3 -top-3 grid size-16 place-items-center rounded-full bg-gradient-to-br to-transparent', toneMap[tone ?? 'brand'])}>
          <Icon className="size-5 -translate-x-1 translate-y-1" />
        </span>
      )}
      <p className="text-sm text-[var(--text-secondary)]">{label}</p>
      <p className="mt-1 text-3xl font-bold tracking-tight">{value}</p>
      {sub && <p className="mt-1 text-xs text-[var(--text-secondary)]">{sub}</p>}
    </Card>
  )
}

export function ProgressBar({ value, className, color = 'var(--series-1)', label }: { value: number; className?: string; color?: string; label?: string }) {
  const v = Math.max(0, Math.min(1, value))
  return (
    <div
      className={clsx('h-2 w-full overflow-hidden rounded-full bg-black/[0.06] dark:bg-white/10', className)}
      role="progressbar"
      aria-valuenow={Math.round(v * 100)}
      aria-valuemin={0}
      aria-valuemax={100}
      aria-label={label}
    >
      <div className="h-full rounded-full transition-[width] duration-500" style={{ width: `${v * 100}%`, background: color }} />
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
    <span className="inline-flex items-center gap-1.5 whitespace-nowrap rounded-full border border-black/[0.08] px-2.5 py-0.5 text-xs font-medium dark:border-white/10">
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

export function Pill({ children, className }: { children: ReactNode; className?: string }) {
  return (
    <span className={clsx('inline-flex items-center rounded-full bg-black/[0.05] px-2.5 py-0.5 text-xs font-medium text-[var(--text-secondary)] dark:bg-white/10', className)}>
      {children}
    </span>
  )
}

export function Markdown({ children }: { children: string }) {
  return (
    <div className="prose prose-sm max-w-none dark:prose-invert prose-headings:mb-2 prose-headings:mt-4 prose-p:my-2 prose-ul:my-2">
      <ReactMarkdown>{children}</ReactMarkdown>
    </div>
  )
}

export function Modal({ open, onClose, title, children }: { open: boolean; onClose: () => void; title: string; children: ReactNode }) {
  if (!open) return null
  return (
    <div className="fixed inset-0 z-50 grid place-items-center bg-black/40 p-4 backdrop-blur-sm" onMouseDown={onClose} role="dialog" aria-modal aria-label={title}>
      <Card className="w-full max-w-lg animate-pop p-6" onMouseDown={(e) => e.stopPropagation()}>
        <h2 className="mb-4 text-lg font-semibold">{title}</h2>
        {children}
      </Card>
    </div>
  )
}
