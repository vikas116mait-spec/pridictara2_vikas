import { ArrowRight, UserPlus, Users } from 'lucide-react'
import { useState, type FormEvent } from 'react'
import { Link } from 'react-router-dom'
import { Alert, Button, Card, EmptyState, ErrorState, Input, PageHeader, Pill, RiskBadge, Spinner } from '../components/ui'
import { ApiError, post } from '../lib/api'
import { pct, timeAgo } from '../lib/format'
import { useApi } from '../lib/hooks'
import { useT } from '../lib/i18n'
import type { Progress, UserSummary } from '../lib/types'

function ChildCard({ child }: { child: UserSummary }) {
  const { t } = useT()
  const { data: p } = useApi<Progress>(`/analytics/student/${child.id}/progress`)
  const latest = p?.timeline.at(-1)
  return (
    <Link to={`/students/${child.id}`}>
      <Card className="group p-6 transition hover:-translate-y-0.5 hover:shadow-lg">
        <div className="flex items-center gap-4">
          <span className="grid size-12 place-items-center rounded-2xl bg-gradient-to-br from-brand-500 to-violet-600 text-lg font-semibold text-white">{child.full_name[0]}</span>
          <div className="flex-1">
            <p className="font-semibold">{child.full_name}</p>
            <p className="text-sm text-[var(--text-secondary)]">{t('Grade {n}', { n: child.grade_level })}{child.section ? ` · ${t('Section {s}', { s: child.section })}` : ''}</p>
          </div>
          <ArrowRight className="size-5 text-[var(--text-secondary)] transition group-hover:translate-x-1" />
        </div>
        <div className="mt-5 grid grid-cols-3 gap-3 text-center">
          <div><p className="text-xl font-bold">{p?.assessments ?? '—'}</p><p className="text-xs text-[var(--text-secondary)]">{t('skill checks')}</p></div>
          <div><p className="text-xl font-bold">{pct(p?.summary.latest_accuracy)}</p><p className="text-xs text-[var(--text-secondary)]">{t('latest score')}</p></div>
          <div><p className="text-xl font-bold">{p ? `${p.summary.mastered_concepts}/${p.summary.concepts_tracked}` : '—'}</p><p className="text-xs text-[var(--text-secondary)]">{t('topics mastered')}</p></div>
        </div>
        {latest && <div className="mt-4 flex items-center gap-2"><RiskBadge level={latest.risk_level} /><Pill>{t('Last activity {when}', { when: timeAgo(latest.date) })}</Pill></div>}
      </Card>
    </Link>
  )
}

/** A parent adds another child with that child's family code. */
function AddChild({ onAdded, open: startOpen }: { onAdded: () => void; open?: boolean }) {
  const { t } = useT()
  const [open, setOpen] = useState(Boolean(startOpen))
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

  if (!open) return <Button variant="secondary" icon={UserPlus} onClick={() => setOpen(true)}>{t('Add a child')}</Button>
  return (
    <Card className="p-5">
      <p className="font-semibold">{t('Add a child')}</p>
      <p className="mt-0.5 text-sm text-[var(--text-secondary)]">{t("Type your child's family code. Your child finds it under Me > For my parents, or their teacher can give it to you.")}</p>
      <form onSubmit={submit} className="mt-3 flex flex-wrap items-end gap-2">
        <Input aria-label={t('Family code')} placeholder="ABCD-EFGH" autoCapitalize="characters" autoComplete="off" spellCheck={false} maxLength={20} className="w-44 font-mono uppercase tracking-widest" value={code} onChange={(e) => setCode(e.target.value)} />
        <Button type="submit" loading={busy} disabled={code.replace(/[^a-z0-9]/gi, '').length < 8}>{t('Add')}</Button>
      </form>
      {msg && <div className="mt-3"><Alert tone={msg.tone}>{msg.text}</Alert></div>}
    </Card>
  )
}

export default function ParentPage() {
  const { t } = useT()
  const { data, error, loading, reload } = useApi<UserSummary[]>('/parent/children')
  if (loading && !data) return <Spinner label={t('Loading…')} />
  if (error) return <ErrorState error={{ message: t(error.message) }} onRetry={reload} />
  return (
    <div>
      <PageHeader eyebrow={t('Family')} title={t('Your children')} subtitle={t('Reports appear once a teacher has reviewed them.')}
        action={data!.length > 0 ? <AddChild onAdded={reload} /> : undefined} />
      {data!.length === 0 ? (
        <div className="space-y-4">
          <Card><EmptyState icon={Users} title={t('No linked children yet')}>{t("Add your child with their family code below, or ask the school to link your account.")}</EmptyState></Card>
          <AddChild onAdded={reload} open />
        </div>
      ) : (
        <div className="grid gap-4 md:grid-cols-2">{data!.map((c) => <ChildCard key={c.id} child={c} />)}</div>
      )}
    </div>
  )
}
