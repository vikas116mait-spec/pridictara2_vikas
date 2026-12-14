import { ArrowRight, Users } from 'lucide-react'
import { Link } from 'react-router-dom'
import { Card, EmptyState, ErrorState, PageHeader, Pill, RiskBadge, Spinner } from '../components/ui'
import { pct, timeAgo } from '../lib/format'
import { useApi } from '../lib/hooks'
import type { Progress, UserSummary } from '../lib/types'

function ChildCard({ child }: { child: UserSummary }) {
  const { data: p } = useApi<Progress>(`/analytics/student/${child.id}/progress`)
  const latest = p?.timeline.at(-1)
  return (
    <Link to={`/students/${child.id}`}>
      <Card className="group p-6 transition hover:-translate-y-0.5 hover:shadow-lg">
        <div className="flex items-center gap-4">
          <span className="grid size-12 place-items-center rounded-2xl bg-gradient-to-br from-brand-500 to-violet-600 text-lg font-semibold text-white">{child.full_name[0]}</span>
          <div className="flex-1">
            <p className="font-semibold">{child.full_name}</p>
            <p className="text-sm text-[var(--text-secondary)]">Grade {child.grade_level}{child.section ? ` · Section ${child.section}` : ''}</p>
          </div>
          <ArrowRight className="size-5 text-[var(--text-secondary)] transition group-hover:translate-x-1" />
        </div>
        <div className="mt-5 grid grid-cols-3 gap-3 text-center">
          <div><p className="text-xl font-bold">{p?.assessments ?? '—'}</p><p className="text-xs text-[var(--text-secondary)]">assessments</p></div>
          <div><p className="text-xl font-bold">{pct(p?.summary.latest_accuracy)}</p><p className="text-xs text-[var(--text-secondary)]">latest accuracy</p></div>
          <div><p className="text-xl font-bold">{p ? `${p.summary.mastered_concepts}/${p.summary.concepts_tracked}` : '—'}</p><p className="text-xs text-[var(--text-secondary)]">mastered</p></div>
        </div>
        {latest && <div className="mt-4 flex items-center gap-2"><RiskBadge level={latest.risk_level} /><Pill>Last activity {timeAgo(latest.date)}</Pill></div>}
      </Card>
    </Link>
  )
}

export default function ParentPage() {
  const { data, error, loading, reload } = useApi<UserSummary[]>('/parent/children')
  if (loading && !data) return <Spinner />
  if (error) return <ErrorState error={error} onRetry={reload} />
  return (
    <div>
      <PageHeader eyebrow="Family" title="Your children" subtitle="Reports appear once a teacher has reviewed them." />
      {data!.length === 0 ? (
        <Card><EmptyState icon={Users} title="No linked children yet">Ask your school administrator to link your account to your child's.</EmptyState></Card>
      ) : (
        <div className="grid gap-4 md:grid-cols-2">{data!.map((c) => <ChildCard key={c.id} child={c} />)}</div>
      )}
    </div>
  )
}
