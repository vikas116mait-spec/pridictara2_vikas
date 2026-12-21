import clsx from 'clsx'
import { ArrowRight, Check, ClipboardCheck, Hourglass, Repeat2, Route as RouteIcon } from 'lucide-react'
import { useState } from 'react'
import { Link } from 'react-router-dom'
import { ApiError, post } from '../lib/api'
import { dateShort } from '../lib/format'
import { useApi } from '../lib/hooks'
import { useT } from '../lib/i18n'
import { FOLLOWUP_STATUS, OUTCOME, VERDICT } from '../lib/followups'
import type { FollowupBrief, FollowupStatus, StageScore } from '../lib/types'
import { Button, Card, CardHeader, StatusBadge } from './ui'

export function FollowupStatusBadge({ status }: { status: FollowupStatus }) {
  const { t } = useT()
  const s = FOLLOWUP_STATUS[status]
  return <StatusBadge status={s.status} label={t(s.label)} />
}

const STEPS = [
  { id: 'verify', label: 'Check' },
  { id: 'teach', label: 'Learn' },
  { id: 'apply', label: 'Try alone' },
  { id: 'reflect', label: 'Think back' },
  { id: 'recheck', label: 'One week later' },
] as const
const ORDER = ['verify', 'teach', 'apply', 'reflect', 'recheck', 'done']

function score(s: StageScore | null, t: ReturnType<typeof useT>['t']) {
  return s ? t('{right} of {n} right', { right: s.right, n: s.total }) : null
}

/** The five steps of a follow-up as a row: what each showed, so far. */
export function FollowupSteps({ f }: { f: FollowupBrief }) {
  const { t } = useT()
  const s = f.summary
  const at = ORDER.indexOf(f.stage)
  const result: Record<string, string | null> = {
    verify: score(s?.verify ?? null, t),
    teach: s?.teach_skipped ? t('Skipped: no mix-up') : s?.teach ? t('{n} of {total} on their own', { n: s.teach.on_own, total: s.teach.total }) : null,
    apply: score(s?.apply ?? null, t),
    reflect: s?.reflection ? t('Wrote a tip') : null,
    recheck: s?.recheck ? `${score(s.recheck, t)}${s.recheck_early ? ` · ${t('early')}` : ''}` : f.recheck_due_at && f.stage === 'recheck' ? t('Due {date}', { date: dateShort(f.recheck_due_at) }) : null,
  }
  return (
    <ol className="grid grid-cols-5 gap-1.5">
      {STEPS.map((step, i) => {
        const done = at > i || f.stage === 'done'
        const current = at === i && f.stage !== 'done'
        return (
          <li key={step.id} className={clsx('rounded-xl border p-2 text-xs', current ? 'border-brand-500 bg-brand-50 dark:bg-brand-500/10' : 'border-black/[0.06] dark:border-white/10')}>
            <p className="flex items-center gap-1 font-semibold">
              <span className={clsx('grid size-4 place-items-center rounded-full text-[10px] text-white', done ? 'bg-[var(--status-good)]' : current ? 'bg-brand-500' : 'bg-black/20 dark:bg-white/20')}>
                {done ? <Check className="size-3" /> : i + 1}
              </span>
              {t(step.label)}
            </p>
            <p className="mt-1 text-[var(--text-secondary)]">{result[step.id] ?? (done ? '—' : '')}</p>
          </li>
        )
      })}
    </ol>
  )
}

/** The rubric as three ticks or crosses. */
export function RubricLine({ rubric, labels }: { rubric: Record<string, boolean> | null | undefined; labels: Record<string, string> }) {
  const { t } = useT()
  if (!rubric) return null
  return (
    <ul className="space-y-0.5 text-xs">
      {Object.entries(rubric).map(([k, ok]) => (
        <li key={k} className="flex items-start gap-1.5">
          <span className={ok ? 'text-[var(--status-good)]' : 'text-[var(--status-critical)]'} aria-label={ok ? t('Met') : t('Not met')}>{ok ? '✓' : '✗'}</span>
          <span>{t(labels[k] ?? k)}</span>
        </li>
      ))}
    </ul>
  )
}


/** One follow-up as a card: status, the five steps and the outcome. */
export function FollowupCard({ f, showStudent = false, link = true }: { f: FollowupBrief; showStudent?: boolean; link?: boolean }) {
  const { t } = useT()
  const outcome = f.summary?.outcome ? OUTCOME[f.summary.outcome] : null
  return (
    <div className="avoid-break rounded-2xl border border-black/[0.06] p-4 dark:border-white/10">
      <div className="mb-3 flex flex-wrap items-center gap-2">
        <p className="font-semibold">{showStudent && f.student_name ? `${f.student_name} · ` : ''}{f.title}</p>
        <FollowupStatusBadge status={f.status} />
        {f.verdict && <StatusBadge status={f.verdict === 'dismissed' ? 'neutral' : 'warning'} label={t(VERDICT[f.verdict])} />}
        {outcome && <StatusBadge status={outcome.status} label={t(outcome.label)} />}
        <span className="text-xs text-[var(--text-secondary)]">{t('Started {date}', { date: dateShort(f.created_at) })}</span>
        {link && <Link to={`/followup/${f.id}`} className="no-print ml-auto inline-flex items-center gap-1 text-sm font-medium text-brand-600 dark:text-brand-300">{t('Open')} <ArrowRight className="size-4" /></Link>}
      </div>
      <FollowupSteps f={f} />
      {outcome && <p className="mt-2 text-sm text-[var(--text-secondary)]">{t(outcome.text)}</p>}
    </div>
  )
}

/** On the report: what happened after the finding. */
export function ReportFollowups({ items }: { items: FollowupBrief[] }) {
  const { t } = useT()
  if (!items.length) return null
  return (
    <Card>
      <CardHeader icon={RouteIcon} title={t('After this report')} subtitle={t('The follow-up: the check, the lesson, work alone and a recheck a week later')} />
      <div className="space-y-3 p-5 pt-3">{items.map((f) => <FollowupCard key={f.id} f={f} />)}</div>
    </Card>
  )
}

/** On the student's home page: follow-ups waiting for them. */
export function MyFollowups() {
  const { t } = useT()
  const { data } = useApi<FollowupBrief[]>('/followups/mine')
  const open = (data ?? []).filter((f) => f.stage !== 'done')
  if (!open.length) return null
  return (
    <Card>
      <CardHeader icon={Repeat2} title={t('Your follow-ups')} subtitle={t('Set after your skill check: short steps to check and fix one idea')} />
      <ul className="space-y-2 p-5 pt-3">
        {open.map((f) => {
          const waiting = f.status === 'waiting_week'
          return (
            <li key={f.id} className="flex flex-wrap items-center gap-3 rounded-2xl border border-black/[0.06] p-3 dark:border-white/10">
              <span className="grid size-9 place-items-center rounded-xl bg-brand-50 text-brand-600 dark:bg-brand-500/10 dark:text-brand-300">{waiting ? <Hourglass className="size-4" /> : <ClipboardCheck className="size-4" />}</span>
              <div className="min-w-0 flex-1">
                <p className="font-medium">{f.title}</p>
                <p className="text-xs text-[var(--text-secondary)]">{waiting ? t('One more question on {date}, to see what you remember.', { date: dateShort(f.recheck_due_at) }) : t(FOLLOWUP_STATUS[f.status].label)}</p>
              </div>
              {!waiting && <Link to={`/followup/${f.id}`}><Button size="sm" icon={ArrowRight}>{f.status === 'not_started' ? t('Start') : t('Continue')}</Button></Link>}
            </li>
          )
        })}
      </ul>
    </Card>
  )
}

/** "Check this finding" on a report topic: assigns the matching activity to this student, or shows the one already open. */
export function CheckFinding({ activityId, studentId, reportId, conceptId, existing, onDone }: {
  activityId: string; studentId: string; reportId: string; conceptId: string; existing?: FollowupBrief; onDone: () => void
}) {
  const { t } = useT()
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  if (existing) {
    return (
      <Link to={`/followup/${existing.id}`} className="no-print inline-flex items-center gap-2 text-sm font-medium text-brand-600 dark:text-brand-300">
        <Repeat2 className="size-4" /> {t('Follow-up')}: {t(FOLLOWUP_STATUS[existing.status].label)} <ArrowRight className="size-4" />
      </Link>
    )
  }
  async function assign() {
    setBusy(true)
    setError(null)
    try {
      await post('/followups', { student_ids: [studentId], activity_id: activityId, concept_id: conceptId, report_id: reportId })
      onDone()
    } catch (e) {
      setError(e instanceof ApiError ? e.message : t('Could not start the follow-up'))
    } finally {
      setBusy(false)
    }
  }
  return (
    <div className="no-print">
      <Button size="sm" variant="secondary" icon={Repeat2} loading={busy} onClick={assign}>{t('Check this finding')}</Button>
      <p className="mt-1 text-xs text-[var(--text-secondary)]">{t('Two quick questions for the student, a short lesson if needed, and a recheck a week later.')}</p>
      {error && <p className="mt-1 text-xs text-[var(--status-critical)]">{error}</p>}
    </div>
  )
}
