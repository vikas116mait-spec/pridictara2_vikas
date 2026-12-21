import { ArrowRight, UserPlus, Users, X } from 'lucide-react'
import { useState, type FormEvent } from 'react'
import { Link } from 'react-router-dom'
import { Alert, Avatar, Button, Card, EmptyState, ErrorState, IconChip, Input, PageHeader, Pill, RiskBadge, Spinner } from '../components/ui'
import { ApiError, post } from '../lib/api'
import { pct, timeAgo } from '../lib/format'
import { useApi } from '../lib/hooks'
import { useT } from '../lib/i18n'
import type { Progress, UserSummary } from '../lib/types'

function ChildCard({ child }: { child: UserSummary }) {
  const { t } = useT()
  const { data: p } = useApi<Progress>(`/analytics/student/${child.id}/progress`)
  const latest = p?.timeline.at(-1)
  const stats = [
    { value: p?.assessments ?? '—', label: t('skill checks') },
    { value: pct(p?.summary.latest_accuracy), label: t('latest score') },
    { value: p ? `${p.summary.mastered_concepts}/${p.summary.concepts_tracked}` : '—', label: t('topics mastered') },
  ]
  return (
    <Link to={`/students/${child.id}`} className="group block rounded-2xl">
      <Card className="h-full p-5 transition group-hover:-translate-y-0.5 group-hover:border-line-strong group-hover:shadow-raised sm:p-6">
        <div className="flex items-center gap-4">
          <Avatar name={child.full_name} size="lg" />
          <div className="min-w-0 flex-1">
            <p className="truncate text-lg font-semibold">{child.full_name}</p>
            <p className="text-sm text-muted">{t('Grade {n}', { n: child.grade_level })}{child.section ? ` · ${t('Section {s}', { s: child.section })}` : ''}</p>
          </div>
          <span className="grid size-9 shrink-0 place-items-center rounded-full bg-surface-3 text-muted transition group-hover:bg-brand-600 group-hover:text-white"><ArrowRight className="size-4" /></span>
        </div>
        <div className="mt-5 grid grid-cols-3 gap-2 text-center sm:gap-3">
          {stats.map((st) => (
            <div key={st.label} className="rounded-xl bg-surface-2 px-2 py-3 ring-1 ring-inset ring-line">
              <p className="text-xl font-bold tabular">{st.value}</p>
              <p className="mt-0.5 text-xs text-muted">{st.label}</p>
            </div>
          ))}
        </div>
        {latest && <div className="mt-4 flex flex-wrap items-center gap-2"><RiskBadge level={latest.risk_level} /><Pill>{t('Last activity {when}', { when: timeAgo(latest.date) })}</Pill></div>}
      </Card>
    </Link>
  )
}

/** A parent adds another child with that child's family code. */
function AddChild({ onAdded, onClose }: { onAdded: () => void; onClose?: () => void }) {
  const { t } = useT()
  const [code, setCode] = useState('')
  const [busy, setBusy] = useState(false)
  const [msg, setMsg] = useState<{ tone: 'success' | 'error'; text: string } | null>(null)

  async function submit(e: FormEvent) {
    e.preventDefault()
    setBusy(true)
    setMsg(null)
    try {
      await post('/parent/link-child', { code })
      setMsg({ tone: 'success', text: t('Done. Your child now shows on this page.') })
      setCode('')
      onAdded()
    } catch (err) {
      setMsg({ tone: 'error', text: err instanceof ApiError ? t(err.message) : t('Could not add the child') })
    } finally {
      setBusy(false)
    }
  }

  return (
    <Card className="p-5 animate-fade-up sm:p-6">
      <div className="flex items-start gap-3">
        <IconChip icon={UserPlus} tone="brand" />
        <div className="min-w-0 flex-1">
          <p className="font-semibold">{t('Add a child')}</p>
          <p className="mt-0.5 text-sm text-muted">{t("Type your child's family code. Your child finds it under Me > For my parents, or their teacher can give it to you.")}</p>
        </div>
        {onClose && <Button variant="ghost" size="sm" icon={X} aria-label={t('Close')} onClick={onClose} />}
      </div>
      <form onSubmit={submit} className="mt-4 flex items-end gap-2">
        <div className="min-w-0 flex-1 sm:w-56 sm:flex-none">
          <Input aria-label={t('Family code')} placeholder="ABCD-EFGH" autoCapitalize="characters" autoComplete="off" spellCheck={false} maxLength={20} className="font-mono uppercase tracking-widest" value={code} onChange={(e) => setCode(e.target.value)} />
        </div>
        <Button type="submit" className="min-h-11 sm:min-h-10" loading={busy} disabled={code.replace(/[^a-z0-9]/gi, '').length < 8}>{t('Add')}</Button>
      </form>
      {msg && <div className="mt-3"><Alert tone={msg.tone}>{msg.text}</Alert></div>}
    </Card>
  )
}

export default function ParentPage() {
  const { t } = useT()
  const { data, error, loading, reload } = useApi<UserSummary[]>('/parent/children')
  const [adding, setAdding] = useState(false)
  if (loading && !data) return <Spinner label={t('Loading…')} />
  if (error) return <ErrorState error={{ message: t(error.message) }} onRetry={reload} />
  return (
    <div>
      <PageHeader eyebrow={t('Family')} title={t('Your children')} subtitle={t('Reports appear once a teacher has reviewed them.')}
        action={data!.length > 0 && !adding ? <Button variant="secondary" icon={UserPlus} onClick={() => setAdding(true)}>{t('Add a child')}</Button> : undefined} />
      {data!.length === 0 ? (
        <div className="space-y-4">
          <Card><EmptyState icon={Users} title={t('No linked children yet')}>{t("Add your child with their family code below, or ask the school to link your account.")}</EmptyState></Card>
          <AddChild onAdded={reload} />
        </div>
      ) : (
        <div className="space-y-4">
          {adding && <AddChild onAdded={reload} onClose={() => setAdding(false)} />}
          <div className="grid grid-cols-1 gap-4 md:grid-cols-2">{data!.map((c) => <ChildCard key={c.id} child={c} />)}</div>
        </div>
      )}
    </div>
  )
}
