import { CheckCircle2, ClipboardCheck, Hourglass, Inbox, Repeat2, Search, Send } from 'lucide-react'
import { useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { ClassPicker } from '../../components/ClassPicker'
import { FollowupCard } from '../../components/Followups'
import { Alert, Button, Card, CardHeader, EmptyState, ErrorState, MasteryBadge, PageHeader, Spinner } from '../../components/ui'
import { ApiError, post, qs } from '../../lib/api'
import { dateShort, pct } from '../../lib/format'
import { useApi } from '../../lib/hooks'
import { useT } from '../../lib/i18n'
import type { FollowupBrief, FollowupQueue } from '../../lib/types'

/** The teacher's list of follow-ups: who to check, whose check to judge, rechecks due, loops to close. */
export default function FollowupsPage() {
  const { t } = useT()
  const [params] = useSearchParams()
  const [classId, setClassId] = useState(params.get('class_id') ?? '')
  const { data, error, loading, reload } = useApi<FollowupQueue>(`/followups/queue${qs({ class_id: classId || undefined })}`)
  const [picked, setPicked] = useState<Set<string>>(new Set())
  const [busy, setBusy] = useState(false)
  const [message, setMessage] = useState<{ tone: 'success' | 'error'; text: string } | null>(null)

  if (loading) return <Spinner />
  if (error) return <ErrorState error={error} onRetry={reload} />
  const q = data!
  const key = (n: FollowupQueue['needs_check'][number]) => `${n.student_id}|${n.activity_id}|${n.report_id}`

  async function assign() {
    setBusy(true)
    setMessage(null)
    let made = 0
    try {
      // One request per student, so each follow-up is tied to that student's own report.
      for (const n of q.needs_check.filter((x) => picked.has(key(x)))) {
        const r = await post<{ created: string[] }>('/followups', { student_ids: [n.student_id], activity_id: n.activity_id, concept_id: n.concept_id, report_id: n.report_id })
        made += r.created.length
      }
      setMessage({ tone: 'success', text: t(made === 1 ? 'Sent to 1 student.' : 'Sent to {n} students.', { n: made }) })
      setPicked(new Set())
      reload()
    } catch (e) {
      setMessage({ tone: 'error', text: e instanceof ApiError ? e.message : t('Could not send') })
    } finally {
      setBusy(false)
    }
  }

  const sections: { key: keyof Omit<FollowupQueue, 'needs_check'>; title: string; sub: string; icon: typeof Inbox }[] = [
    { key: 'to_verdict', title: 'Check done: give your verdict', sub: 'Did the check confirm the report finding?', icon: ClipboardCheck },
    { key: 'to_review', title: 'Finished: review and close', sub: 'The recheck a week later is done', icon: CheckCircle2 },
    { key: 'recheck_due', title: 'Recheck open', sub: 'The week has passed (or you opened it): waiting for the student', icon: Repeat2 },
    { key: 'waiting', title: 'Waiting for the student', sub: 'Started or in progress, or waiting for the week to pass', icon: Hourglass },
    { key: 'finished', title: 'Closed', sub: 'The most recent', icon: CheckCircle2 },
  ]
  const empty = !q.needs_check.length && sections.every((s) => !q[s.key].length)

  return (
    <div className="space-y-6">
      <PageHeader
        title={t('Follow-ups')}
        subtitle={t('Check a report finding with the student, teach it, and recheck a week later')}
        action={<ClassPicker value={classId} onChange={id => { setPicked(new Set()); setClassId(id) }} className="w-full sm:w-48" />}
      />
      {message && <Alert tone={message.tone}>{message.text}</Alert>}
      {empty && <Card><EmptyState icon={Inbox} title={t('Nothing to follow up yet')}>{t('When a report shows a finding an activity can check (for now: perimeter or area), the student appears here.')}</EmptyState></Card>}

      {q.needs_check.length > 0 && (
        <Card>
          <CardHeader icon={Search} title={t('Needs a quick check')} subtitle={t('Their latest report shows a possible mix-up and there is no follow-up on it since')}
            action={<Button size="sm" icon={Send} loading={busy} disabled={!picked.size} onClick={assign}>{t('Send to {n} selected', { n: picked.size })}</Button>} />
          <ul className="divide-y divide-line px-5 pb-3">
            {q.needs_check.map((n) => (
              <li key={key(n)} className="flex flex-wrap items-center gap-3 py-3">
                <input type="checkbox" className="size-4 shrink-0 accent-brand-600" aria-label={t('Select {name}', { name: n.student_name ?? '' })} checked={picked.has(key(n))}
                  onChange={(e) => { const s = new Set(picked); if (e.target.checked) s.add(key(n)); else s.delete(key(n)); setPicked(s) }} />
                <div className="min-w-0 flex-1 basis-52">
                  <p className="font-semibold">{n.student_name ?? n.student_id} · <span className="font-normal">{n.title}</span></p>
                  <div className="mt-1 flex flex-wrap items-center gap-1.5 text-xs text-muted">
                    {n.topics.slice(0, 3).map((tp) => <span key={tp.concept_id} className="inline-flex items-center gap-1">{tp.concept_name ?? tp.concept_id} <MasteryBadge status={tp.status} />{tp.score != null ? ` ${pct(tp.score)}` : ''}</span>)}
                  </div>
                </div>
                <Link to={`/report/${n.report_id}`} className="ml-7 text-sm font-medium text-brand-700 hover:underline dark:text-brand-300 sm:ml-0">{t('Report of {date}', { date: dateShort(n.report_date) })}</Link>
              </li>
            ))}
          </ul>
          <p className="px-5 pb-4 text-xs text-muted">
            <button type="button" className="font-semibold text-brand-700 hover:underline dark:text-brand-300" onClick={() => setPicked(new Set(q.needs_check.map(key)))}>{t('Select all')}</button>
            {' · '}{t('Each student gets two quick questions; a short lesson only if the mix-up shows; one question a week later.')}
          </p>
        </Card>
      )}

      {sections.map((s) => q[s.key].length > 0 && (
        <Card key={s.key}>
          <CardHeader icon={s.icon} title={`${t(s.title)} (${q[s.key].length})`} subtitle={t(s.sub)} />
          <div className="space-y-3 p-5 pt-3">{q[s.key].map((f: FollowupBrief) => <FollowupCard key={f.id} f={f} showStudent />)}</div>
        </Card>
      ))}
    </div>
  )
}
