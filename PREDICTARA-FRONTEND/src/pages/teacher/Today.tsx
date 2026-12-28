import { useState } from 'react'
import { Link } from 'react-router-dom'
import { ArrowRight, CalendarClock, ClipboardCheck, ListChecks, Repeat2, School } from 'lucide-react'
import { Card, CardHeader, ErrorState, PageHeader, Select, Spinner } from '../../components/ui'
import { qs } from '../../lib/api'
import { useAuth } from '../../lib/auth'
import { useApi } from '../../lib/hooks'
import type { ClassDetail, ClassInfo, FollowupQueue, QueueItem } from '../../lib/types'

export default function Today() {
  const admin = useAuth().user?.role === 'ADMIN'
  const classes = useApi<{ classes: ClassInfo[] }>('/classes')
  const [picked, setPicked] = useState<string | null>(null)
  if (classes.error) return <ErrorState error={classes.error} onRetry={classes.reload} />
  if (!classes.data) return <Spinner />
  const list = classes.data.classes
  const selected = picked ?? list.find(c => c.mine)?.id ?? ''
  return <>
    <PageHeader eyebrow="Teacher" title="Today" subtitle="Review reports, check progress and plan the next lesson."
      action={<Select label="Students" value={selected} onChange={e => setPicked(e.target.value)}>
        <option value="">{admin ? 'All school students' : 'All my classes'}</option>
        {list.map(c => <option key={c.id} value={c.id}>{c.name} · {c.subject}{c.mine && ' (yours)'}</option>)}
      </Select>} />
    {!list.length && <Card className="mb-5 p-4 text-sm">{admin
      ? <Link className="font-semibold underline" to="/teacher/classes">Assign teachers and students in Classes</Link>
      : 'Ask your admin to assign you a class. Reviews and results will appear here once students are enrolled.'}</Card>}
    <Priorities key={selected} classId={selected} />
  </>
}

function Priorities({ classId }: { classId: string }) {
  const filter = qs({ class_id: classId || undefined })
  const reports = useApi<QueueItem[]>('/moderator/queue' + filter)
  const followups = useApi<FollowupQueue>('/followups/queue' + filter)
  const roster = useApi<ClassDetail>(classId ? '/classes/' + classId : null)
  const failed = [reports, followups, roster].find(x => x.error)
  if (failed?.error) return <ErrorState error={failed.error} onRetry={failed.reload} />
  const queue = followups.data
  if (!reports.data || !queue || roster.loading) return <Spinner />
  const pending = reports.data.filter(r => r.status === 'PENDING')
  const late = (r: QueueItem) => r.sla_remaining.startsWith('Overdue')
  const overdue = pending.filter(late)
  const work = roster.data?.assignments.filter(a => a.overdue && a.done < a.students) ?? []
  const priorities = [
    { title: 'Reports to review', count: pending.length, detail: overdue.length + ' past the review target', to: '/teacher' + filter, icon: ClipboardCheck },
    { title: 'Follow-ups to review', count: queue.to_verdict.length + queue.to_review.length, detail: queue.needs_check.length + ' suggested checks to assign', to: '/teacher/followups' + filter, icon: Repeat2 },
    ...(classId ? [{ title: 'Overdue assignments', count: work.length, detail: work.reduce((n, a) => n + a.students - a.done, 0) + ' outstanding submissions', to: '/teacher/classes/' + classId, icon: CalendarClock }] : []),
  ]
  return <div className="space-y-5">
    <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
      {priorities.map(({ title, count, detail, to, icon: Icon }) =>
        <Link key={title} to={to} className="rounded-2xl border border-line bg-surface p-5 transition hover:border-brand-500">
          <div className="flex items-center justify-between text-sm font-semibold">{title}<Icon className="size-5 text-brand-500" /></div>
          <p className="my-2 text-3xl font-bold tabular">{count}</p>
          <p className="text-sm text-muted">{detail}</p>
        </Link>)}
    </div>
    <Card>
      <CardHeader title="Review next" subtitle="Overdue reports first, then the oldest waiting reports." />
      {!pending.length && <p className="p-5 text-sm text-muted">No reports awaiting review.</p>}
      <div className="divide-y divide-line px-5">{pending.sort((a, b) => Number(late(b)) - Number(late(a)) || a.submitted_at.localeCompare(b.submitted_at)).slice(0, 5).map(r =>
        <Link key={r.id} to={r.can_validate ? '/teacher' + filter : '/report/' + r.id} className="flex flex-wrap items-center gap-3 py-4 text-sm hover:underline">
          <span className="min-w-40 flex-1"><strong>{r.student_name}</strong><span className="block text-muted">{r.grade} · {r.subject}</span></span>
          <span className={late(r) ? 'text-amber-700 dark:text-amber-300' : 'text-muted'}>{r.escalated && 'Priority · '}{r.sla_remaining}</span><ArrowRight className="size-4" />
        </Link>)}</div>
    </Card>
    <div className="flex flex-wrap gap-5 text-sm font-semibold">
      <Link className="flex items-center gap-2 hover:underline" to={'/teacher/classes' + (classId ? '/' + classId : '')}><School className="size-4" />Students and assignments</Link>
      <Link className="flex items-center gap-2 hover:underline" to="/teacher/questions"><ListChecks className="size-4" />Review question bank</Link>
      <Link className="flex items-center gap-2 hover:underline" to={'/teacher/analytics' + filter}>Class analytics <ArrowRight className="size-4" /></Link>
    </div>
  </div>
}
