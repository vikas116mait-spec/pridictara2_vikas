import clsx from 'clsx'
import { AlertTriangle, CheckCircle2, ClipboardCheck, Eye, Hourglass } from 'lucide-react'
import { useState } from 'react'
import { Link } from 'react-router-dom'
import { Alert, Button, Card, EmptyState, ErrorState, Modal, PageHeader, Pill, Spinner, StatTile, Textarea } from '../../components/ui'
import { ApiError, post, qs } from '../../lib/api'
import { timeAgo } from '../../lib/format'
import { useApi } from '../../lib/hooks'
import { ClassPicker } from '../../components/ClassPicker'
import type { QueueItem } from '../../lib/types'

export default function ReviewQueue() {
  const [classId, setClassId] = useState('')
  const { data, error, loading, reload } = useApi<QueueItem[]>(`/moderator/queue${qs({ class_id: classId || undefined })}`)
  const [filter, setFilter] = useState<'PENDING' | 'APPROVED'>('PENDING')
  const [target, setTarget] = useState<QueueItem | null>(null)
  const [remarks, setRemarks] = useState('')
  const [busy, setBusy] = useState(false)
  const [actionError, setActionError] = useState<string | null>(null)

  if (loading && !data) return <Spinner />
  if (error) return <ErrorState error={error} onRetry={reload} />
  const items = data ?? []
  const pending = items.filter((i) => i.status === 'PENDING')
  const overdue = pending.filter((i) => i.sla_remaining.startsWith('Overdue'))
  const shown = items.filter((i) => i.status === filter)

  async function approve() {
    if (!target) return
    setBusy(true)
    setActionError(null)
    try {
      await post(`/moderator/approve/${target.id}`, { teacher_remarks: remarks || undefined })
      setTarget(null)
      setRemarks('')
      reload()
    } catch (e) {
      setActionError(e instanceof ApiError ? e.message : 'Approval failed')
    } finally {
      setBusy(false)
    }
  }

  return (
    <div>
      <PageHeader eyebrow="Teacher" title="Review queue" subtitle="Check each AI diagnosis, add a note, and release it to the student and parents." />
      <div className="mb-6 grid grid-cols-1 gap-4 sm:grid-cols-3">
        <StatTile icon={Hourglass} label="Awaiting review" value={pending.length} />
        <StatTile icon={AlertTriangle} tone="orange" label="Past SLA" value={overdue.length} sub="Older than the review target" />
        <StatTile icon={CheckCircle2} tone="aqua" label="Released" value={items.length - pending.length} />
      </div>

      <div className="mb-4 flex flex-wrap items-end justify-between gap-3">
      <div className="inline-flex rounded-xl border border-black/10 p-1 dark:border-white/15" role="tablist">
        {(['PENDING', 'APPROVED'] as const).map((f) => (
          <button key={f} role="tab" aria-selected={filter === f} onClick={() => setFilter(f)} className={clsx('rounded-lg px-4 py-1.5 text-sm', filter === f ? 'bg-brand-600 text-white' : 'text-[var(--text-secondary)]')}>
            {f === 'PENDING' ? `Pending (${pending.length})` : 'Released'}
          </button>
        ))}
      </div>
      <ClassPicker value={classId} onChange={setClassId} />
      </div>

      {shown.length === 0 ? (
        <Card><EmptyState icon={ClipboardCheck} title={filter === 'PENDING' ? 'All caught up!' : 'Nothing released yet'}>{filter === 'PENDING' ? 'New diagnostics will show up here as students finish them.' : undefined}</EmptyState></Card>
      ) : (
        <div className="space-y-3">
          {shown.map((item) => (
            <Card key={item.id} className="flex flex-col gap-4 p-5 sm:flex-row sm:items-center animate-fade-up">
              <span className="grid size-11 shrink-0 place-items-center rounded-xl bg-gradient-to-br from-brand-500 to-violet-600 font-semibold text-white">{item.student_name[0]}</span>
              <div className="min-w-0 flex-1">
                <div className="flex flex-wrap items-center gap-2">
                  <p className="font-semibold">{item.student_name}</p>
                  <Pill>{item.grade} · {item.subject}</Pill>
                  <Pill className={item.sla_remaining.startsWith('Overdue') ? 'text-[var(--status-critical)]' : ''}>{item.status === 'PENDING' ? item.sla_remaining : `Released ${timeAgo(item.dispatched_at)}`}</Pill>
                </div>
                <p className="mt-1 text-sm"><span className="text-[var(--text-secondary)]">Main gap:</span> {item.detected_gap}</p>
                <p className="mt-1 line-clamp-2 text-sm text-[var(--text-secondary)]">{item.ai_summary}</p>
                {item.teacher_remarks && <p className="mt-1 text-sm italic">“{item.teacher_remarks}”</p>}
              </div>
              <div className="flex shrink-0 gap-2">
                <Link to={`/report/${item.id}`}><Button variant="secondary" size="sm" icon={Eye}>Open</Button></Link>
                {item.status === 'PENDING' && <Button size="sm" icon={CheckCircle2} onClick={() => { setTarget(item); setRemarks(''); setActionError(null) }}>Approve</Button>}
              </div>
            </Card>
          ))}
        </div>
      )}

      <Modal open={Boolean(target)} onClose={() => setTarget(null)} title={`Approve ${target?.student_name}'s report`}>
        <p className="mb-3 text-sm text-[var(--text-secondary)]">The report and your note will become visible to the student and their parents.</p>
        <Textarea label="Note (optional)" placeholder="e.g. Agreed. Scheduled a 15-minute session on equivalent fractions." value={remarks} onChange={(e) => setRemarks(e.target.value)} />
        {actionError && <div className="mt-3"><Alert tone="error">{actionError}</Alert></div>}
        <div className="mt-5 flex justify-end gap-2">
          <Button variant="secondary" onClick={() => setTarget(null)}>Cancel</Button>
          <Button icon={CheckCircle2} loading={busy} onClick={approve}>Approve &amp; release</Button>
        </div>
      </Modal>
    </div>
  )
}
