import { ArrowRight, Award, BookOpenCheck, Brain, CheckCircle2, ClipboardList, FileText, Flame, Layers, Sparkles, Target, TrendingUp } from 'lucide-react'
import { useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { ApiError, post } from '../lib/api'
import { AccuracyTrend, MasteryBars } from '../components/charts'
import { useTutor } from '../components/Tutor'
import { Button, Card, CardHeader, EmptyState, ErrorState, PageHeader, Pill, ProgressBar, RiskBadge, Spinner, StatTile } from '../components/ui'
import { useAuth } from '../lib/auth'
import { dateShort, greeting, humanize, pct } from '../lib/format'
import { useApi } from '../lib/hooks'
import type { Dashboard, Progress } from '../lib/types'

export default function StudentDashboard() {
  const { user } = useAuth()
  const params = useParams()
  const studentId = params.studentId ?? user!.id
  const isSelf = studentId === user!.id
  const dash = useApi<Dashboard>(`/student/dashboard/${studentId}`)
  const prog = useApi<Progress>(`/analytics/student/${studentId}/progress`)
  const tutor = useTutor()
  const navigate = useNavigate()
  const [starting, setStarting] = useState(false)
  const [startError, setStartError] = useState<string | null>(null)

  async function retake(target: { mode: string; chapter_id: string | null; concept_id: string | null }) {
    setStarting(true)
    setStartError(null)
    try {
      const view = await post<{ session_id: string }>('/diagnostic/adaptive/start', { mode: target.mode, chapter_id: target.chapter_id, concept_id: target.concept_id, reassessment: true })
      navigate(`/test/adaptive/${view.session_id}`)
    } catch (e) {
      setStartError(e instanceof ApiError ? e.message : 'Could not start the retake')
      setStarting(false)
    }
  }

  if (dash.loading && !dash.data) return <Spinner />
  if (dash.error) return <ErrorState error={dash.error} onRetry={dash.reload} />
  const d = dash.data!
  const p = prog.data
  const name = isSelf ? user!.full_name.split(' ')[0] : d.student_name ?? 'Student'
  const latest = p?.timeline.at(-1)
  const gaps = Array.from(new Set([...(d.prerequisite_gaps ?? []), ...(d.weak_concepts ?? [])]))
  const conceptName = (id: string) => p?.concepts.find((c) => c.concept_id === id)?.concept_name ?? humanize(id)
  const hasData = d.total_assessments > 0
  const modules = d.recommended_modules ?? []
  const modulesDone = modules.filter((m) => m.status === 'completed').length

  return (
    <div className="space-y-6">
      {isSelf ? (
        <div className="relative overflow-hidden rounded-3xl bg-gradient-to-br from-brand-600 via-brand-600 to-violet-600 p-6 text-white shadow-lg shadow-brand-600/20 sm:p-8 animate-fade-up">
          <div className="absolute -right-10 -top-10 size-56 rounded-full bg-white/10 blur-2xl" />
          <p className="text-sm text-white/80">{greeting()},</p>
          <h1 className="mt-1 text-3xl font-bold">{name} 👋</h1>
          <p className="mt-2 max-w-xl text-white/85">
            {hasData ? <>Next up: <strong>{d.next_recommended_activity}</strong></> : 'Take your first diagnostic to discover exactly where you shine and what to work on.'}
          </p>
          {startError && <p className="mt-2 text-sm text-white" role="alert">{startError}</p>}
          <div className="mt-5 flex flex-wrap gap-3">
            {d.next_action?.type === 'reassess' && (() => {
              const target = d.next_action
              return <Button variant="ghost" className="bg-white text-brand-700 hover:bg-white/90 dark:hover:bg-white/90" icon={TrendingUp} loading={starting} onClick={() => retake(target)}>Retake to measure progress</Button>
            })()}
            <Link to="/diagnostic/new"><Button variant="ghost" className="bg-white text-brand-700 hover:bg-white/90 dark:hover:bg-white/90" icon={Brain}>Start a diagnostic</Button></Link>
            {gaps.length > 0 && <Link to="/practice"><Button variant="ghost" className="bg-white/15 text-white hover:bg-white/25 dark:hover:bg-white/25" icon={BookOpenCheck}>Practice weak topics</Button></Link>}
          </div>
        </div>
      ) : (
        <PageHeader eyebrow="Student overview" title={name} subtitle={d.next_recommended_activity} />
      )}

      <div className="grid grid-cols-2 gap-4 lg:grid-cols-4">
        <StatTile icon={ClipboardList} label="Assessments" value={d.total_assessments} sub={`${d.reassessment_count} reassessment${d.reassessment_count === 1 ? '' : 's'}`} />
        <StatTile icon={Target} tone="violet" label="Latest accuracy" value={pct(p?.summary.latest_accuracy)}
          sub={p?.summary.accuracy_change != null ? `${p.summary.accuracy_change >= 0 ? '▲' : '▼'} ${Math.abs(Math.round(p.summary.accuracy_change * 100))} pts since first` : 'Across your latest assessment'} />
        <StatTile icon={Award} tone="aqua" label="Concepts mastered" value={`${p?.summary.mastered_concepts ?? 0}/${p?.summary.concepts_tracked ?? 0}`} sub="Mastered in your latest results" />
        <StatTile icon={Flame} tone="orange" label="First-try practice" value={pct(d.practice_stats.first_attempt_accuracy)} sub={`${d.practice_stats.total_practice_attempts} practice answers`} />
      </div>

      {!hasData ? (
        <Card><EmptyState icon={Brain} title="No assessments yet">Results, mastery charts and your personal study plan will appear here after the first diagnostic.</EmptyState></Card>
      ) : (
        <>
          <div className="grid gap-6 lg:grid-cols-5">
            <Card className="lg:col-span-3">
              <CardHeader icon={TrendingUp} title="Accuracy over time" subtitle="Each point is one assessment. The dashed line marks mastery." />
              <div className="p-5 pt-3">{p && p.timeline.length > 0 ? <AccuracyTrend points={p.timeline} /> : prog.error ? <ErrorState error={prog.error} onRetry={prog.reload} /> : <Spinner />}</div>
            </Card>
            <Card className="lg:col-span-2">
              <CardHeader icon={Target} title="Focus areas" subtitle="Fix these first: they block later topics." />
              <div className="space-y-2 p-5 pt-4">
                {gaps.length === 0 ? (
                  <p className="text-sm text-[var(--text-secondary)]">No open gaps — great work! 🎉</p>
                ) : (
                  gaps.slice(0, 5).map((g) => (
                    <div key={g} className="flex items-center justify-between gap-2 rounded-xl border border-black/[0.06] p-3 dark:border-white/10">
                      <div className="min-w-0">
                        <p className="truncate text-sm font-medium">{conceptName(g)}</p>
                        {d.prerequisite_gaps.includes(g) && <Pill className="mt-1">Prerequisite gap</Pill>}
                      </div>
                      <div className="flex shrink-0 gap-1">
                        <Button size="sm" variant="ghost" icon={Sparkles} onClick={() => tutor.open({ concept_id: g, concept_name: conceptName(g), starter: 'Explain this simply' })} aria-label={`Ask tutor about ${conceptName(g)}`} />
                        {isSelf && <Link to={`/practice?concept=${encodeURIComponent(g)}`}><Button size="sm" variant="secondary">Practice</Button></Link>}
                      </div>
                    </div>
                  ))
                )}
              </div>
            </Card>
          </div>

          <Card>
            <CardHeader icon={Layers} title="Learning modules" subtitle={modules.length ? `${modulesDone} of ${modules.length} completed · recommended from the latest diagnostic, foundations first` : 'Recommended from the latest diagnostic'} />
            {modules.length === 0 ? (
              <p className="p-5 pt-3 text-sm text-[var(--text-secondary)]">No modules are needed right now — nothing in the latest diagnostic needs fixing.</p>
            ) : (
              <ul className="grid gap-3 p-5 pt-3 sm:grid-cols-2 xl:grid-cols-3">
                {modules.map((m, i) => (
                  <li key={m.module_id} className="rounded-xl border border-black/[0.06] p-3 dark:border-white/10">
                    <div className="flex items-start justify-between gap-2">
                      <p className="text-sm font-medium"><span className="mr-1.5 text-[var(--text-secondary)]">{i + 1}.</span>{m.concept_name ?? humanize(m.concept_id)}</p>
                      {m.status === 'completed' && <CheckCircle2 className="size-4 shrink-0 text-[var(--status-good)]" aria-label="Completed" />}
                    </div>
                    <div className="mt-1.5 flex flex-wrap gap-1">
                      <Pill>{m.status === 'completed' ? 'Completed' : m.status === 'in_progress' ? 'In progress' : 'Not started'}</Pill>
                      {m.is_additional ? <Pill>Extra support</Pill> : m.is_prerequisite && <Pill>Foundation</Pill>}
                    </div>
                    <ProgressBar value={m.progress_percent / 100} className="mt-3 h-1.5" label={`${m.concept_name ?? m.concept_id} progress`} />
                    {isSelf && m.status !== 'completed' && <Link to={`/practice?concept=${encodeURIComponent(m.concept_id)}`} className="mt-3 inline-flex items-center gap-1 text-xs font-medium text-brand-600 hover:underline dark:text-brand-300">{m.status === 'in_progress' ? 'Continue' : 'Start'} <ArrowRight className="size-3" /></Link>}
                  </li>
                ))}
              </ul>
            )}
          </Card>

          <div className="grid gap-6 lg:grid-cols-5">
            <Card className="lg:col-span-3">
              <CardHeader icon={Award} title="Concept mastery" subtitle="Latest score for every concept assessed" />
              <div className="p-5 pt-3">
                {p && p.concepts.length > 0 ? <MasteryBars items={p.concepts.map((c) => ({ name: c.concept_name, score: c.latest, status: c.points.at(-1)?.status }))} /> : prog.error ? <ErrorState error={prog.error} onRetry={prog.reload} /> : p ? <p className="text-sm text-[var(--text-secondary)]">No concepts assessed yet.</p> : <Spinner />}
              </div>
            </Card>
            <Card className="lg:col-span-2">
              <CardHeader icon={FileText} title="Reports" subtitle="Tap one to see the full diagnosis" />
              <ul className="divide-y divide-black/5 p-2 dark:divide-white/5">
                {[...(p?.timeline ?? [])].reverse().slice(0, 6).map((t) => (
                  <li key={t.report_id}>
                    <Link to={`/report/${t.report_id}`} className="flex items-center justify-between gap-3 rounded-xl px-3 py-3 hover:bg-black/[0.03] dark:hover:bg-white/[0.04]">
                      <div>
                        <p className="text-sm font-medium">{t.is_reassessment ? 'Reassessment' : 'Diagnostic'} · {pct(t.accuracy)}</p>
                        <p className="text-xs text-[var(--text-secondary)]">{dateShort(t.date)} · {t.questions} question{t.questions === 1 ? '' : 's'}{t.subject ? ` · ${t.subject}` : ''}</p>
                      </div>
                      <div className="flex items-center gap-2"><RiskBadge level={t.risk_level} /><ArrowRight className="size-4 text-[var(--text-secondary)]" /></div>
                    </Link>
                  </li>
                ))}
              </ul>
              {latest && <p className="px-5 pb-4 text-xs text-[var(--text-secondary)]">Latest: {dateShort(latest.date)}</p>}
            </Card>
          </div>
        </>
      )}
    </div>
  )
}
