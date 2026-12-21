/* Celebration widgets for the student side. The logic lives in lib/fun.ts. */
import clsx from 'clsx'
import { Lock, Star } from 'lucide-react'
import type { CSSProperties } from 'react'
import { badgesFor, levelFor, type Activity, type Piece } from '../lib/fun'
import { useT } from '../lib/i18n'

export function ConfettiLayer({ pieces }: { pieces: Piece[] }) {
  if (!pieces.length) return null
  return (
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
    </div>
  )
}

export function Toast({ message }: { message: string | null }) {
  return (
    <div className="pointer-events-none fixed inset-x-0 bottom-6 z-50 flex justify-center px-4" aria-live="polite">
      {message && (
        <div className="animate-pop rounded-full bg-gradient-to-r from-brand-600 to-violet-600 px-5 py-2.5 text-sm font-semibold text-white shadow-lg shadow-brand-600/30">
          {message}
        </div>
      )}
    </div>
  )
}

export function LevelBar({ activity, className }: { activity: Activity; className?: string }) {
  const l = levelFor(activity)
  const { t } = useT()
  return (
    <div className={clsx('rounded-2xl bg-white/15 p-4 backdrop-blur-sm', className)}>
      <div className="flex items-center gap-3">
        <span className="grid size-11 shrink-0 place-items-center rounded-xl bg-white text-lg font-extrabold text-brand-700 shadow-sm">{l.level}</span>
        <div className="min-w-0 flex-1">
          <p className="flex items-center gap-1 text-xs font-medium uppercase tracking-wider text-white/75"><Star className="size-3" /> {t('Level {n}', { n: l.level })}</p>
          <p className="truncate font-semibold">{l.title}</p>
        </div>
        <p className="tabular text-right text-sm font-semibold">{l.xp}<span className="text-xs font-normal text-white/75"> {t('pts')}</span></p>
      </div>
      <div className="mt-3 h-2.5 overflow-hidden rounded-full bg-white/20" role="progressbar" aria-valuenow={l.into} aria-valuemin={0} aria-valuemax={l.need} aria-label={t('Level {n} progress', { n: l.level })}>
        <div className="h-full rounded-full bg-gradient-to-r from-amber-300 to-yellow-200 transition-[width] duration-700" style={{ width: `${(l.into / l.need) * 100}%` }} />
      </div>
      <p className="mt-1.5 text-xs text-white/80">{t('{n} pts to level {next} · earn points by practising and finishing lessons', { n: l.need - l.into, next: l.level + 1 })}</p>
    </div>
  )
}

export function BadgeGrid({ activity }: { activity: Activity }) {
  const badges = badgesFor(activity)
  const { t } = useT()
  return (
    <ul className="grid grid-cols-2 gap-3 p-5 pt-4 sm:grid-cols-4 xl:grid-cols-7">
      {badges.map((b) => (
        <li key={b.id} className={clsx('flex flex-col items-center rounded-2xl border p-3 text-center transition', b.earned ? 'border-transparent bg-gradient-to-b from-black/[0.02] to-transparent dark:from-white/[0.04]' : 'border-dashed border-black/10 dark:border-white/10')}>
          <span className={clsx('grid size-12 place-items-center rounded-2xl', b.earned ? `bg-gradient-to-br ${b.tone} text-white shadow-md` : 'bg-black/[0.05] text-[var(--text-secondary)] dark:bg-white/10')}>
            {b.earned ? <b.icon className="size-6" /> : <Lock className="size-5" />}
          </span>
          <p className={clsx('mt-2 text-xs font-semibold', !b.earned && 'text-[var(--text-secondary)]')}>{b.title}</p>
          <p className="mt-0.5 text-[11px] leading-tight text-[var(--text-secondary)]">{b.earned ? t('Unlocked ✓') : b.how}</p>
        </li>
      ))}
    </ul>
  )
}
