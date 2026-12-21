/* Celebration widgets for the student side. The logic lives in lib/fun.ts. */
import clsx from 'clsx'
import { Lock, Star } from 'lucide-react'
import type { CSSProperties } from 'react'
import { createPortal } from 'react-dom'
import { badgesFor, levelFor, type Activity, type Piece } from '../lib/fun'
import { useT } from '../lib/i18n'

export function ConfettiLayer({ pieces }: { pieces: Piece[] }) {
  if (!pieces.length) return null
  return createPortal(
    <div className="pointer-events-none fixed inset-0 z-[60] overflow-hidden" aria-hidden>
      {pieces.map((p) => (
        <span
          key={p.id}
          className="confetti-piece"
          style={{
            left: `${p.left}%`, width: p.w, height: p.h, background: p.color, borderRadius: p.round ? '9999px' : '2px',
            animationDelay: `${p.delay}s`, animationDuration: `${p.duration}s`, '--dx': `${p.dx}px`, '--rot': `${p.rot}deg`,
          } as CSSProperties}
        />
      ))}
    </div>,
    document.body,
  )
}

export function Toast({ message }: { message: string | null }) {
  return createPortal(
    <div className="pointer-events-none fixed inset-x-0 bottom-[max(1.5rem,calc(env(safe-area-inset-bottom)+1rem))] z-50 flex justify-center px-4" aria-live="polite">
      {message && (
        <div className="animate-pop rounded-full bg-gradient-to-r from-brand-600 to-violet-600 px-5 py-3 text-sm font-semibold text-white shadow-xl shadow-brand-600/30 ring-1 ring-white/20">
          {message}
        </div>
      )}
    </div>,
    document.body,
  )
}

export function LevelBar({ activity, className }: { activity: Activity; className?: string }) {
  const l = levelFor(activity)
  const { t } = useT()
  return (
    <div className={clsx('rounded-2xl bg-white/[0.14] p-4 ring-1 ring-inset ring-white/20 backdrop-blur-md sm:p-5', className)}>
      <div className="flex items-center gap-3">
        <span className="relative grid size-12 shrink-0 place-items-center rounded-2xl bg-white text-xl font-extrabold text-brand-700 shadow-lg shadow-indigo-950/20">
          {l.level}
          <Star className="absolute -right-1.5 -top-1.5 size-5 fill-amber-300 text-amber-300 drop-shadow" aria-hidden />
        </span>
        <div className="min-w-0 flex-1">
          <p className="text-[11px] font-semibold uppercase tracking-wider text-white/70">{t('Level {n}', { n: l.level })}</p>
          <p className="truncate text-lg font-bold leading-tight">{l.title}</p>
        </div>
        <p className="text-right"><span className="block text-xl font-bold leading-none">{l.xp}</span><span className="text-[11px] font-medium text-white/70">{t('pts')}</span></p>
      </div>
      <div className="mt-4 h-2.5 overflow-hidden rounded-full bg-white/20" role="progressbar" aria-valuenow={l.into} aria-valuemin={0} aria-valuemax={l.need} aria-label={t('Level {n} progress', { n: l.level })}>
        <div className="h-full rounded-full bg-gradient-to-r from-amber-300 to-yellow-200 shadow-[0_0_12px_rgb(253_224_71/0.6)] transition-[width] duration-700" style={{ width: `${(l.into / l.need) * 100}%` }} />
      </div>
      <p className="mt-2 text-xs leading-snug text-white/80">{t('{n} pts to level {next} · earn points by practising and finishing lessons', { n: l.need - l.into, next: l.level + 1 })}</p>
    </div>
  )
}

export function BadgeGrid({ activity }: { activity: Activity }) {
  const badges = badgesFor(activity)
  const { t } = useT()
  return (
    <ul className="grid grid-cols-2 gap-3 p-5 pt-4 min-[480px]:grid-cols-3 md:grid-cols-4 xl:grid-cols-7">
      {badges.map((b) => (
        <li key={b.id} className={clsx('flex flex-col items-center rounded-2xl border p-3 pt-4 text-center transition', b.earned ? 'border-line bg-gradient-to-b from-surface-2 to-surface' : 'border-dashed border-line-strong')}>
          <span className={clsx('grid size-14 place-items-center rounded-2xl', b.earned ? `bg-gradient-to-br ${b.tone} text-white shadow-lg ring-4 ring-white/60 dark:ring-white/10` : 'bg-surface-3 text-subtle')}>
            {b.earned ? <b.icon className="size-7" /> : <Lock className="size-5" />}
          </span>
          <p className={clsx('mt-2.5 text-xs font-bold', !b.earned && 'text-muted')}>{b.title}</p>
          <p className="mt-0.5 text-[11px] leading-tight text-muted">{b.earned ? t('Unlocked ✓') : b.how}</p>
        </li>
      ))}
    </ul>
  )
}
