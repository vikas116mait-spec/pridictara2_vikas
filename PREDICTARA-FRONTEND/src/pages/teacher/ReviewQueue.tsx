import { WrittenQueue } from '../../components/CreativeTask'
import { AlertTriangle, CheckCircle2, ClipboardCheck, Eye, Hourglass } from 'lucide-react'
import { useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { Alert, Avatar, Button, Card, EmptyState, ErrorState, Modal, ModalActions, PageHeader, Pill, Segmented, Spinner, StatTile, Textarea } from '../../components/ui'
import { ApiError, post, qs } from '../../lib/api'
import { timeAgo } from '../../lib/format'
import { useApi } from '../../lib/hooks'
import { ClassPicker } from '../../components/ClassPicker'
import Benchmark from './Benchmark'
import { DiagnosisCheck } from './DiagnosisCheck'
import type { QueueItem } from '../../lib/types'

export default function ReviewQueue() {
  const [params] = useSearchParams()
  const [classId, setClassId] = useState(params.get('class_id') ?? '')
  const { data, error, loading, reload } = useApi<QueueItem[]>(`/moderator/queue${qs({ class_id: classId || undefined })}`, true)
  const [filter, setFilter] = useState<'PENDING' | 'APPROVED'>('PENDING')
  const [checking, setChecking] = useState<QueueItem | null>(null)
  const [target, setTarget] = useState<QueueItem | null>(null)
  const [remarks, setRemarks] = useState('')
  const [busy, setBusy] = useState(false)
  const [actionError, setActionError] = useState<string | null>(null)

  if (loading && !data) return <Spinner />
  if (error) return <ErrorState error={error} onRetry={reload} />
  const items = data ?? []
  const pending = items.filter((i) => i.status === 'PENDING')
  const overdue = pending.filter((i) => i.sla_remaining.startsWith('Overdue'))
  const checked = items.filter(i => i.validation)
  const compared = checked.reduce((n,i) => n + i.validation!.compared, 0)
  const matched = checked.reduce((n,i) => n + i.validation!.matched, 0)
  const skipped = checked.reduce((n,i) => n + i.validation!.skipped, 0)
  const escalated = pending.filter(i => i.escalated).length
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
      <WrittenQueue teacher />
      <PageHeader eyebrow="Teacher" title="Review queue" subtitle="Check each AI diagnosis, add a note, and release it to the student and parents." />
      <div className="mb-6 grid grid-cols-2 gap-3 sm:grid-cols-3 sm:gap-4">
        <StatTile icon={Hourglass} label="Awaiting review" value={pending.length} />
        <StatTile icon={AlertTriangle} tone="orange" label="Past SLA" value={overdue.length} sub="Older than the review target" />
        <div className="col-span-2 sm:col-span-1 [&>*]:h-full"><StatTile icon={CheckCircle2} tone="aqua" label="Released" value={items.length - pending.length} /></div>
      </div>

      <div className="mb-4 flex flex-wrap items-end justify-between gap-3">
        <Segmented label="Show" value={filter} onChange={setFilter} options={[
          { value: 'PENDING', label: 'Pending', count: pending.length },
          { value: 'APPROVED', label: 'Released', count: items.length - pending.length },
        ]} />
        <ClassPicker value={classId} onChange={setClassId} className="w-full sm:w-48" />
      </div>

      <div className="mb-4 space-y-3">
        {escalated > 0 && filter === 'PENDING' && <Alert tone="warning">{escalated} reports are at least a day past the review deadline. Review the oldest first or ask the school administrator to help.</Alert>}
        <Card className="p-4 text-sm">
          <p className="font-semibold">Teacher agreement · {compared ? matched + '/' + compared + ' topic decisions (' + Math.round(100 * matched / compared) + '%)' : 'No comparable decisions yet'}</p>
          <p className="mt-1 text-muted">{checked.length} reports checked · {skipped} inconclusive topics excluded. Check answers before opening the diagnosis. Agreement measures how often both identified the same gap status.</p>
          <Benchmark classId={classId} key={classId + checked.length} />
        </Card>
      </div>
      {checking && <DiagnosisCheck key={checking.id} item={checking} close={() => setChecking(null)} refresh={reload} />}
      {shown.length === 0 ? (
        <Card><EmptyState icon={ClipboardCheck} title={filter === 'PENDING' ? 'All caught up!' : 'Nothing released yet'}>{filter === 'PENDING' ? 'New diagnostics will show up here as students finish them.' : undefined}</EmptyState></Card>
      ) : (
        <div className="space-y-3">
          {shown.map((item) => (
            <Card key={item.id} className="flex flex-col gap-4 p-4 animate-fade-up sm:flex-row sm:items-center sm:p-5">
              <div className="flex min-w-0 flex-1 gap-3 sm:gap-4">
              <Avatar name={item.student_name} />
              <div className="min-w-0 flex-1">
                <div className="flex flex-wrap items-center gap-2">
                  <p className="font-semibold">{item.student_name}</p>
                  <Pill>{item.grade} · {item.subject}</Pill>
                  <Pill tone={item.status !== 'PENDING' ? 'success' : item.sla_remaining.startsWith('Overdue') ? 'danger' : 'warning'}>{item.status === 'PENDING' ? item.sla_remaining : `Released ${timeAgo(item.dispatched_at)}`}</Pill>
                </div>
                {item.escalated && <Pill tone="danger">Priority review</Pill>}
                {item.can_validate ? <Button className="mt-2" variant="soft" size="sm" onClick={() => setChecking(item)}>Check answers first</Button>
                  : <p className="mt-1 text-sm"><span className="text-muted">Main gap · </span>{item.detected_gap}</p>}
                {item.validation && <p className="text-sm text-muted">{item.validation.matched}/{item.validation.compared} agreements · {item.validation.skipped} inconclusive</p>}
                <p className="mt-1 line-clamp-2 text-sm text-muted">{item.ai_summary}</p>
                {item.teacher_remarks && <p className="mt-1 text-sm italic">“{item.teacher_remarks}”</p>}
              </div>
              </div>
              <div className="grid shrink-0 auto-cols-fr grid-flow-col gap-2 sm:flex">
                <Link to={`/report/${item.id}`} className="block"><Button variant="secondary" size="sm" icon={Eye} className="w-full">Open</Button></Link>
                {item.status === 'PENDING' && <Button size="sm" icon={CheckCircle2} onClick={() => { setTarget(item); setRemarks(''); setActionError(null) }}>Approve</Button>}
              </div>
            </Card>
          ))}
        </div>
      )}

      <Modal open={Boolean(target)} onClose={() => setTarget(null)} title={`Approve ${target?.student_name}'s report`}>
        <p className="mb-3 text-sm text-muted">The report and your note will become visible to the student and their parents.</p>
        <Textarea label="Note (optional)" placeholder="e.g. Agreed. Scheduled a 15-minute session on equivalent fractions." value={remarks} onChange={(e) => setRemarks(e.target.value)} />
        {actionError && <div className="mt-3"><Alert tone="error">{actionError}</Alert></div>}
        <ModalActions className="mt-5">
          <Button variant="secondary" onClick={() => setTarget(null)}>Cancel</Button>
          <Button icon={CheckCircle2} loading={busy} onClick={approve}>Approve &amp; release</Button>
        </ModalActions>
      </Modal>
    </div>
  )
}
