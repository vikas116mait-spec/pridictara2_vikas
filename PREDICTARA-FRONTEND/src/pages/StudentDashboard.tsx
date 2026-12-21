import { ArrowRight, Award, BookOpenCheck, Brain, CheckCircle2, ClipboardList, FileText, Flame, Layers, PlayCircle, Sparkles, Target, Trophy, TrendingDown, TrendingUp } from 'lucide-react'
import { useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { ApiError, post } from '../lib/api'
import { AccuracyTrend, MasteryBars } from '../components/charts'
import { BadgeGrid, LevelBar } from '../components/fun'
import { badgesFor, type Activity } from '../lib/fun'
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
  const upNext = modules.find((m) => m.status !== 'completed')
  const activity: Activity = {
    assessments: d.total_assessments,
    reassessments: d.reassessment_count,
    practiceAnswers: d.practice_stats.total_practice_attempts,
    firstTryAccuracy: d.practice_stats.first_attempt_accuracy,
    modulesCompleted: d.completed_modules?.length ?? modulesDone,
    conceptsMastered: p?.summary.mastered_concepts ?? 0,
    accuracyChange: p?.summary.accuracy_change ?? null,
  }
  const earned = badgesFor(activity).filter((b) => b.earned).length
  const timeline = p?.timeline ?? []

  return (
    <div className="space-y-6">
      {isSelf ? (
        <div className="relative grid gap-6 overflow-hidden rounded-3xl bg-gradient-to-br from-brand-600 via-brand-600 to-violet-600 p-6 text-white shadow-lg shadow-brand-600/20 sm:p-8 lg:grid-cols-[1fr_320px] lg:items-center animate-fade-up">
          <div className="absolute -right-10 -top-10 size-56 rounded-full bg-white/10 blur-2xl" />
          <div className="absolute -bottom-16 left-1/3 size-48 rounded-full bg-violet-300/20 blur-3xl" />
          <div className="relative">
          <p className="text-sm text-white/80">{greeting()},</p>
          <h1 className="mt-1 text-3xl font-bold">{name} 👋</h1>
          <p className="mt-2 max-w-xl text-white/85">
            {hasData ? <>Next up: <strong>{d.next_recommended_activity}</strong></> : 'Ready for an adventure? Take your first diagnostic to discover where you shine and what to work on next. No marks, no pressure.'}
          </p>
          {startError && <p className="mt-2 text-sm text-white" role="alert">{startError}</p>}
          <div className="mt-5 flex flex-wrap gap-3">
            {upNext && <Link to={`/practice?concept=${encodeURIComponent(upNext.concept_id)}`}><Button variant="ghost" className="bg-amber-300 text-amber-950 shadow-md shadow-amber-900/20 hover:bg-amber-200 dark:hover:bg-amber-200" icon={PlayCircle}>{upNext.status === 'in_progress' ? 'Continue' : 'Start'}: {upNext.concept_name ?? humanize(upNext.concept_id)}</Button></Link>}
            {d.next_action?.type === 'reassess' && (() => {
              const target = d.next_action
              return <Button variant="ghost" className="bg-white text-brand-700 hover:bg-white/90 dark:hover:bg-white/90" icon={TrendingUp} loading={starting} onClick={() => retake(target)}>Retake to measure progress</Button>
            })()}
            <Link to="/diagnostic/new"><Button variant="ghost" className="bg-white text-brand-700 hover:bg-white/90 dark:hover:bg-white/90" icon={Brain}>Start a diagnostic</Button></Link>
            {gaps.length > 0 && !upNext && <Link to="/practice"><Button variant="ghost" className="bg-white/15 text-white hover:bg-white/25 dark:hover:bg-white/25" icon={BookOpenCheck}>Practice weak topics</Button></Link>}
          </div>
          </div>
          <LevelBar activity={activity} className="relative" />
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

      {isSelf && (
        <Card className="animate-fade-up">
          <CardHeader icon={Trophy} title="Your badges" subtitle={`${earned} of ${badgesFor(activity).length} unlocked · every one is earned by real learning`} />
          <BadgeGrid activity={activity} />
        </Card>
      )}

      {!hasData ? (
        <Card><EmptyState icon={Brain} title="No assessments yet" action={isSelf ? <Link to="/diagnostic/new"><Button icon={Brain}>Take my first diagnostic</Button></Link> : undefined}>Results, mastery charts and your personal study plan will appear here after the first diagnostic.</EmptyState></Card>
      ) : (
        <>
          <div className="grid gap-6 lg:grid-cols-5">
            <Card className="min-w-0 lg:col-span-3">
              <CardHeader icon={TrendingUp} title="Accuracy over time" subtitle="Each point is one assessment. The dashed line marks mastery." />
              <div className="p-5 pt-3">{p && p.timeline.length > 0 ? <AccuracyTrend points={p.timeline} /> : prog.error ? <ErrorState error={prog.error} onRetry={prog.reload} /> : <Spinner />}</div>
            </Card>
            <Card className="min-w-0 lg:col-span-2">
              <CardHeader icon={Target} title={isSelf ? 'Your next wins' : 'Focus areas'} subtitle={isSelf ? 'Master these to unlock the topics that build on them.' : 'Fix these first: they block later topics.'} />
              <div className="space-y-2 p-5 pt-4">
                {gaps.length === 0 ? (
                  <div className="rounded-xl bg-emerald-50 p-4 text-center dark:bg-emerald-500/10"><p className="text-2xl">🏆</p><p className="mt-1 text-sm font-medium">No open gaps — amazing work!</p><p className="text-xs text-[var(--text-secondary)]">Try another chapter to keep levelling up.</p></div>
                ) : (
                  gaps.slice(0, 5).map((g) => (
                    <div key={g} className="flex items-center justify-between gap-2 rounded-xl border border-black/[0.06] p-3 dark:border-white/10">
                      <div className="min-w-0">
                        <p className="truncate text-sm font-medium">{conceptName(g)}</p>
                        {d.prerequisite_gaps.includes(g) && <Pill className="mt-1">{isSelf ? 'Unlocks later topics' : 'Prerequisite gap'}</Pill>}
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
                  <li key={m.module_id} className={m.status === 'completed' ? 'rounded-xl border border-emerald-500/30 bg-emerald-50/60 p-3 dark:bg-emerald-500/10' : 'rounded-xl border border-black/[0.06] p-3 transition hover:-translate-y-0.5 hover:shadow-md dark:border-white/10'}>
                    <div className="flex items-start justify-between gap-2">
                      <p className="text-sm font-medium"><span className="mr-1.5 text-[var(--text-secondary)]">{i + 1}.</span>{m.concept_name ?? humanize(m.concept_id)}</p>
                      {m.status === 'completed' && <CheckCircle2 className="size-4 shrink-0 text-[var(--status-good)]" aria-label="Completed" />}
                    </div>
                    <div className="mt-1.5 flex flex-wrap gap-1">
                      <Pill>{m.status === 'completed' ? 'Completed' : m.status === 'in_progress' ? 'In progress' : 'Not started'}</Pill>
                      {m.is_additional ? <Pill>Extra support</Pill> : m.is_prerequisite && <Pill>Foundation</Pill>}
                    </div>
                    <ProgressBar value={m.progress_percent / 100} className="mt-3 h-1.5" color={m.status === 'completed' ? 'var(--status-good)' : undefined} label={`${m.concept_name ?? m.concept_id} progress`} />
                    {isSelf && m.status !== 'completed' && <Link to={`/practice?concept=${encodeURIComponent(m.concept_id)}`} className="mt-3 inline-flex items-center gap-1 text-xs font-medium text-brand-600 hover:underline dark:text-brand-300">{m.status === 'in_progress' ? 'Continue' : 'Start'} <ArrowRight className="size-3" /></Link>}
                  </li>
                ))}
              </ul>
            )}
          </Card>

          <div className="grid gap-6 lg:grid-cols-5">
            <Card className="min-w-0 lg:col-span-3">
              <CardHeader icon={Award} title="Concept mastery" subtitle="Latest score for every concept assessed" />
              <div className="p-5 pt-3">
                {p && p.concepts.length > 0 ? <MasteryBars items={p.concepts.map((c) => ({ name: c.concept_name, score: c.latest, status: c.points.at(-1)?.status }))} /> : prog.error ? <ErrorState error={prog.error} onRetry={prog.reload} /> : p ? <p className="text-sm text-[var(--text-secondary)]">No concepts assessed yet.</p> : <Spinner />}
              </div>
            </Card>
            <Card className="min-w-0 lg:col-span-2">
              <CardHeader icon={FileText} title="Reports" subtitle="Tap one to see the full diagnosis" />
              <ul className="divide-y divide-black/5 p-2 dark:divide-white/5">
                {timeline.map((t, i) => ({ t, prev: timeline[i - 1] })).reverse().slice(0, 6).map(({ t, prev }) => (
                  <li key={t.report_id}>
                    <Link to={`/report/${t.report_id}`} className="flex items-center justify-between gap-3 rounded-xl px-3 py-3 hover:bg-black/[0.03] dark:hover:bg-white/[0.04]">
                      <div>
                        <p className="text-sm font-medium">{t.is_reassessment ? 'Reassessment' : 'Diagnostic'} · {pct(t.accuracy)}</p>
                        <p className="text-xs text-[var(--text-secondary)]">{dateShort(t.date)} · {t.questions} question{t.questions === 1 ? '' : 's'}{t.subject ? ` · ${t.subject}` : ''}</p>
                      </div>
                      <div className="flex items-center gap-2">
                        {isSelf ? (prev && t.accuracy != null && prev.accuracy != null && t.accuracy !== prev.accuracy && (t.accuracy > prev.accuracy
                          ? <span className="inline-flex items-center gap-1 rounded-full bg-emerald-50 px-2 py-0.5 text-xs font-medium text-emerald-700 dark:bg-emerald-500/10 dark:text-emerald-300"><TrendingUp className="size-3" aria-hidden /> +{Math.round((t.accuracy - prev.accuracy) * 100)}</span>
                          : <span className="inline-flex items-center gap-1 rounded-full bg-black/[0.05] px-2 py-0.5 text-xs font-medium text-[var(--text-secondary)] dark:bg-white/10"><TrendingDown className="size-3" aria-hidden /> {Math.round((t.accuracy - prev.accuracy) * 100)}</span>))
                          : <RiskBadge level={t.risk_level} />}
                        <ArrowRight className="size-4 text-[var(--text-secondary)]" /></div>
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
