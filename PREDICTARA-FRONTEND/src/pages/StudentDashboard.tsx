import { RetentionHome } from '../components/RetentionList'
import { WrittenQueue } from '../components/CreativeTask'
import { ArrowRight, Award, Brain, Check, ChevronDown, ClipboardList, FileText, Flame, Layers, PlayCircle, Sparkles, Target, Trophy, TrendingDown, TrendingUp } from 'lucide-react'
import { useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { ApiError, post } from '../lib/api'
import { AccuracyTrend, MasteryBars } from '../components/charts'
import { BadgeGrid, LevelBar } from '../components/fun'
import { badgesFor, type Activity } from '../lib/fun'
import { useTutor } from '../components/Tutor'
import { MyClassWork } from '../components/Assignments'
import { MyFollowups } from '../components/Followups'
import { Button, Card, CardHeader, EmptyState, ErrorState, PageHeader, Pill, ProgressBar, RiskBadge, Skeleton, StatTile } from '../components/ui'
import { useAuth } from '../lib/auth'
import { cn } from '../lib/cn'
import { dateShort, greeting, humanize, pct } from '../lib/format'
import { useApi } from '../lib/hooks'
import { useT } from '../lib/i18n'
import type { Dashboard, Progress } from '../lib/types'

/** The shape of the page while the first data loads, so nothing jumps when it arrives. */
function DashboardSkeleton() {
  return (
    <div className="space-y-6" aria-hidden>
      <div className="skeleton h-56 rounded-3xl sm:h-48" />
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2"><div className="skeleton h-28 rounded-2xl" /><div className="skeleton h-28 rounded-2xl" /></div>
      <Card className="space-y-3 p-5"><Skeleton className="h-5 w-40" /><Skeleton className="h-16 w-full" /><Skeleton className="h-16 w-full" /></Card>
    </div>
  )
}

export default function StudentDashboard() {
  const { user } = useAuth()
  const params = useParams()
  const studentId = params.studentId ?? user!.id
  const isSelf = studentId === user!.id
  const dash = useApi<Dashboard>(`/student/dashboard/${studentId}`)
  const prog = useApi<Progress>(`/analytics/student/${studentId}/progress`)
  const tutor = useTutor()
  const { t } = useT()
  const navigate = useNavigate()
  const [starting, setStarting] = useState(false)
  const [startError, setStartError] = useState<string | null>(null)
  const [allLessons, setAllLessons] = useState(false)

  async function retake(target: { mode: string; chapter_id: string | null; concept_id: string | null }) {
    setStarting(true)
    setStartError(null)
    try {
      const view = await post<{ session_id: string }>('/diagnostic/adaptive/start', { mode: target.mode, chapter_id: target.chapter_id, concept_id: target.concept_id, reassessment: true, difficulty: 'mixed' })
      navigate(`/test/adaptive/${view.session_id}`)
    } catch (e) {
      setStartError(e instanceof ApiError ? e.message : t('Could not start the retake'))
      setStarting(false)
    }
  }

  if (dash.loading && !dash.data) return <DashboardSkeleton />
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
  const retakeTarget = d.next_action?.type === 'reassess' ? d.next_action : null
  // A student sees their next 3 unfinished lessons (or the last 3 if all are done); the rest are one tap away.
  const unfinished = modules.map((m, i) => (m.status !== 'completed' ? i : -1)).filter((i) => i >= 0)
  const shownLessons = new Set(unfinished.length ? unfinished.slice(0, 3) : modules.map((_, i) => i).slice(-3))

  const statsTiles = (
    <div className="grid grid-cols-2 gap-3 sm:gap-4 lg:grid-cols-4">
      <StatTile icon={ClipboardList} label={isSelf ? t('Skill checks') : 'Assessments'} value={d.total_assessments} sub={isSelf ? t(d.reassessment_count === 1 ? '{n} retake' : '{n} retakes', { n: d.reassessment_count }) : `${d.reassessment_count} reassessment${d.reassessment_count === 1 ? '' : 's'}`} />
      <StatTile icon={Target} tone="violet" label={isSelf ? t('Latest score') : 'Latest accuracy'} value={pct(p?.summary.latest_accuracy)}
        sub={p?.summary.accuracy_change != null ? t('{arrow} {n} pts since first comparable test', { arrow: p.summary.accuracy_change >= 0 ? '▲' : '▼', n: Math.abs(Math.round(p.summary.accuracy_change * 100)) }) : t('From the latest result')} />
      <StatTile icon={Award} tone="aqua" label={isSelf ? t('On track this time') : 'Topics on track'} value={`${p?.summary.mastered_concepts ?? 0}/${p?.summary.concepts_tracked ?? 0}`} sub={t('Mastered in your latest results')} />
      <StatTile icon={Flame} tone="orange" label={t('First-try practice')} value={pct(d.practice_stats.first_attempt_accuracy)} sub={t('{n} practice answers', { n: d.practice_stats.total_practice_attempts })} />
    </div>
  )
  const accuracyCard = (
    <Card className="lg:col-span-3">
      <CardHeader icon={TrendingUp} title={isSelf ? t('My scores') : 'Accuracy over time'} subtitle={isSelf ? t('Each dot is one skill check. Above the dashed line means mastered.') : 'Each point is one assessment. The dashed line marks mastery.'} />
      <div className="p-5 pt-3">{p && p.timeline.length > 0 ? <AccuracyTrend points={p.timeline} /> : prog.error ? <ErrorState error={prog.error} onRetry={prog.reload} /> : <Skeleton className="h-56 w-full rounded-xl" />}</div>
    </Card>
  )
  const gapsCard = (
    <Card className={cn(!isSelf && 'lg:col-span-2')}>
      <CardHeader icon={Target} title={isSelf ? t('Topics to practise') : 'Focus areas'} subtitle={isSelf ? t('Practise these to unlock the topics that come next.') : 'Fix these first: they block later topics.'} />
      <div className="space-y-2 p-5 pt-4">
        {gaps.length === 0 ? (
          <div className="rounded-2xl bg-emerald-50 p-5 text-center dark:bg-emerald-500/10"><p className="text-2xl">🏆</p><p className="mt-1 text-sm font-semibold">{t('No open gaps — amazing work!')}</p><p className="text-xs text-muted">{t('Try another chapter to keep levelling up.')}</p></div>
        ) : (
          gaps.slice(0, 5).map((g) => (
            <div key={g} className="flex items-center justify-between gap-2 rounded-xl border border-line p-3">
              <div className="min-w-0">
                <p className="truncate text-sm font-semibold">{conceptName(g)}</p>
                {d.prerequisite_gaps.includes(g) && <Pill tone="brand" className="mt-1">{isSelf ? t('Unlocks later topics') : 'Prerequisite gap'}</Pill>}
              </div>
              <div className="flex shrink-0 gap-1">
                <Button size="sm" variant="ghost" icon={Sparkles} onClick={() => tutor.open({ concept_id: g, concept_name: conceptName(g), starter: t('Explain this simply') })} aria-label={t('Ask tutor about {topic}', { topic: conceptName(g) })} />
                {isSelf && <Link to={`/practice?concept=${encodeURIComponent(g)}`}><Button size="sm" variant="secondary">{t('Practice')}</Button></Link>}
              </div>
            </div>
          ))
        )}
      </div>
    </Card>
  )

  const lessonStatus = (status: string) => status === 'completed' ? t('Completed') : status === 'in_progress' ? t('In progress') : t('Not started')

  // The student's own lessons: a numbered path, done ones ticked, the next one highlighted.
  const lessonPath = (
    <ol className="p-5 pt-4">
      {modules.map((m, i) => ({ m, i })).filter(({ i }) => allLessons || shownLessons.has(i)).map(({ m, i }, k, shown) => {
        const done = m.status === 'completed'
        const next = upNext?.module_id === m.module_id
        return (
          <li key={m.module_id} className="relative flex gap-3 pb-3 last:pb-0 sm:gap-4">
            {k < shown.length - 1 && <span className={cn('absolute left-[19px] top-11 h-[calc(100%-2.5rem)] w-0.5 rounded-full', done ? 'bg-emerald-500/40' : 'bg-line-strong')} aria-hidden />}
            <span className={cn('relative z-10 mt-1 grid size-10 shrink-0 place-items-center rounded-full text-sm font-bold ring-4 ring-surface',
              done ? 'bg-emerald-500 text-white' : next ? 'bg-brand-600 text-white shadow-md shadow-brand-600/30' : 'bg-surface-3 text-muted')}>
              {done ? <Check className="size-5" strokeWidth={3} aria-label={t('Completed')} /> : i + 1}
            </span>
            <div className={cn('min-w-0 flex-1 rounded-2xl border p-4 transition', next ? 'border-brand-500/35 bg-brand-50/60 dark:bg-brand-500/10' : done ? 'border-emerald-500/25 bg-emerald-50/40 dark:bg-emerald-500/[0.06]' : 'border-line')}>
              <div className="flex items-center justify-between gap-3">
                <div className="min-w-0 flex-1">
                  {next && <p className="mb-0.5 text-[11px] font-bold uppercase tracking-wider text-brand-700 dark:text-brand-300">{t('Up next')}</p>}
                  <p className="font-semibold leading-snug">{m.concept_name ?? humanize(m.concept_id)}</p>
                  <div className="mt-1.5 flex flex-wrap gap-1.5">
                    <Pill tone={done ? 'success' : m.status === 'in_progress' ? 'brand' : 'neutral'}>{lessonStatus(m.status)}</Pill>
                    {m.is_additional ? <Pill tone="info">{t('Extra support')}</Pill> : m.is_prerequisite && <Pill tone="warning">{t('Building block')}</Pill>}
                  </div>
                </div>
                {!done && (
                  <Link to={`/practice?concept=${encodeURIComponent(m.concept_id)}`} className="shrink-0">
                    <Button size="sm" variant={next ? 'primary' : 'secondary'} icon={next ? PlayCircle : undefined}>{m.status === 'in_progress' ? t('Continue') : t('Start')}</Button>
                  </Link>
                )}
              </div>
              {!done && m.progress_percent > 0 && <ProgressBar value={m.progress_percent / 100} className="mt-3 h-1.5" label={t('{topic} progress', { topic: m.concept_name ?? m.concept_id })} />}
            </div>
          </li>
        )
      })}
    </ol>
  )

  // The same lessons for a teacher or parent: a compact grid of all of them.
  const lessonGrid = (
    <ul className="grid grid-cols-1 gap-3 p-5 pt-3 sm:grid-cols-2 xl:grid-cols-3">
      {modules.map((m, i) => (
        <li key={m.module_id} className={cn('rounded-xl border p-3.5', m.status === 'completed' ? 'border-emerald-500/30 bg-emerald-50/60 dark:bg-emerald-500/10' : 'border-line')}>
          <div className="flex items-start justify-between gap-2">
            <p className="text-sm font-semibold"><span className="mr-1.5 text-muted">{i + 1}.</span>{m.concept_name ?? humanize(m.concept_id)}</p>
            {m.status === 'completed' && <Check className="size-4 shrink-0 text-[var(--status-good)]" aria-label={t('Completed')} />}
          </div>
          <div className="mt-1.5 flex flex-wrap gap-1">
            <Pill tone={m.status === 'completed' ? 'success' : 'neutral'}>{lessonStatus(m.status)}</Pill>
            {m.is_additional ? <Pill>{t('Extra support')}</Pill> : m.is_prerequisite && <Pill>Foundation</Pill>}
          </div>
          <ProgressBar value={m.progress_percent / 100} className="mt-3 h-1.5" color={m.status === 'completed' ? 'var(--status-good)' : undefined} label={t('{topic} progress', { topic: m.concept_name ?? m.concept_id })} />
        </li>
      ))}
    </ul>
  )

  const modulesCard = (
    <Card className="animate-fade-up">
      <CardHeader icon={Layers} title={isSelf ? t('My lessons') : 'Learning modules'}
        subtitle={isSelf ? (modules.length ? t('{done} of {total} done · do them in order', { done: modulesDone, total: modules.length }) : t('Picked for you from your last skill check')) : modules.length ? `${modulesDone} of ${modules.length} completed · recommended from the latest diagnostic, foundations first` : 'Recommended from the latest diagnostic'}
        action={modules.length > 0 ? <LessonRing done={modulesDone} total={modules.length} /> : undefined} />
      {modules.length === 0 ? (
        <p className="p-5 pt-3 text-sm text-muted">{isSelf ? t('No lessons needed right now. You know everything from your last skill check!') : 'No modules are needed right now — nothing in the latest diagnostic needs fixing.'}</p>
      ) : isSelf ? lessonPath : lessonGrid}
      {isSelf && modules.length > shownLessons.size && (
        <div className="border-t border-line px-5 py-3"><button className="text-sm font-semibold text-brand-700 hover:underline dark:text-brand-300" onClick={() => setAllLessons(!allLessons)}>{allLessons ? t('Show fewer') : t('Show all {n} lessons', { n: modules.length })}</button></div>
      )}
    </Card>
  )
  const masteryCard = (
    <Card className={cn(!isSelf && 'lg:col-span-3')}>
      <CardHeader icon={Award} title={isSelf ? t('Topic by topic') : 'Concept mastery'} subtitle={isSelf ? t('Your latest score in each topic') : 'Latest score for every concept assessed'} />
      <div className="p-5 pt-3">
        {p && p.concepts.length > 0 ? <MasteryBars items={p.concepts.map((c) => ({ name: c.concept_name, score: c.latest, status: c.points.at(-1)?.status }))} /> : prog.error ? <ErrorState error={prog.error} onRetry={prog.reload} /> : p ? <p className="text-sm text-muted">{t('Nothing checked yet.')}</p> : <Skeleton className="h-48 w-full rounded-xl" />}
      </div>
    </Card>
  )
  const reportsCard = (
    <Card className="lg:col-span-2">
      <CardHeader icon={FileText} title={isSelf ? t('My results') : 'Reports'} subtitle={isSelf ? t('Tap one to see it') : 'Tap one to see the full diagnosis'} />
      <ul className="space-y-1 p-2 pt-3">
        {timeline.map((r, i) => ({ r, prev: timeline[i - 1] })).reverse().slice(0, 6).map(({ r, prev }) => (
          <li key={r.report_id}>
            <Link to={`/report/${r.report_id}`} className="group flex items-center justify-between gap-3 rounded-xl px-3 py-2.5 transition hover:bg-surface-2">
              <div className="flex min-w-0 items-center gap-3">
                <span className="grid size-10 shrink-0 place-items-center rounded-xl bg-surface-3 text-sm font-bold tabular">{pct(r.accuracy)}</span>
                <div className="min-w-0">
                  <p className="truncate text-sm font-semibold">{isSelf ? (r.is_reassessment ? t('Retake') : t('Skill check')) : r.is_reassessment ? 'Reassessment' : 'Diagnostic'}{r.subject ? ` · ${r.subject}` : ''}</p>
                  <p className="truncate text-xs text-muted">{dateShort(r.date)} · {t(r.questions === 1 ? '{n} question' : '{n} questions', { n: r.questions ?? 0 })}</p>
                </div>
              </div>
              <div className="flex shrink-0 items-center gap-2">
                {isSelf ? (prev && r.accuracy != null && prev.accuracy != null && r.accuracy !== prev.accuracy && (r.accuracy > prev.accuracy
                  ? <span className="inline-flex items-center gap-1 rounded-full bg-emerald-50 px-2 py-0.5 text-xs font-semibold text-emerald-700 dark:bg-emerald-500/10 dark:text-emerald-300"><TrendingUp className="size-3" aria-hidden /> +{Math.round((r.accuracy - prev.accuracy) * 100)}</span>
                  : <span className="inline-flex items-center gap-1 rounded-full bg-surface-3 px-2 py-0.5 text-xs font-semibold text-muted"><TrendingDown className="size-3" aria-hidden /> {Math.round((r.accuracy - prev.accuracy) * 100)}</span>))
                  : <RiskBadge level={r.risk_level} />}
                <ArrowRight className="size-4 text-subtle transition group-hover:translate-x-0.5 group-hover:text-ink" /></div>
            </Link>
          </li>
        ))}
      </ul>
      {latest && <p className="px-5 pb-4 text-xs text-muted">{t('Latest: {date}', { date: dateShort(latest.date) })}</p>}
    </Card>
  )

  return (
    <div className="space-y-6">
      {isSelf && <><WrittenQueue /><RetentionHome /></>}
      {isSelf ? (
        <section className="relative overflow-hidden rounded-3xl bg-gradient-to-br from-brand-600 via-brand-600 to-violet-600 p-6 text-white shadow-xl shadow-brand-600/20 animate-fade-up sm:p-8">
          <div className="bg-dots absolute inset-0 [mask-image:linear-gradient(to_bottom_left,black,transparent_65%)]" aria-hidden />
          <div className="absolute -right-16 -top-20 size-64 rounded-full bg-white/10 blur-3xl" aria-hidden />
          <div className="absolute -bottom-24 left-1/4 size-64 rounded-full bg-violet-300/25 blur-3xl" aria-hidden />
          <div className="relative grid grid-cols-1 gap-6 lg:grid-cols-[minmax(0,1fr)_340px] lg:items-center">
            <div className="min-w-0">
              <p className="text-sm font-medium text-white/80">{greeting()},</p>
              <h1 className="mt-1 text-3xl font-bold tracking-tight sm:text-4xl">{name} 👋</h1>
              <p className="mt-2 max-w-xl text-[15px] leading-relaxed text-white/85 sm:text-base">
                {!hasData ? t('Start with a quick skill check. It shows what you already know and what to learn next. No marks, no pressure.')
                  : upNext ? t('Here is your next lesson. A few minutes a day makes a big difference.')
                  : retakeTarget ? t('You finished your lessons. Take the skill check again to see how much you have improved!')
                  : t('Great work! Pick a new chapter to keep levelling up.')}
              </p>
              {startError && <p className="mt-3 rounded-lg bg-white/15 px-3 py-2 text-sm text-white" role="alert">{startError}</p>}
              <div className="mt-6 flex flex-col gap-3 sm:flex-row sm:flex-wrap sm:items-center sm:gap-x-5">
                {upNext ? (
                  <Link to={`/practice?concept=${encodeURIComponent(upNext.concept_id)}`} className="sm:w-auto"><Button size="lg" variant="accent" className="w-full sm:w-auto" icon={PlayCircle}>{t(upNext.status === 'in_progress' ? 'Continue: {topic}' : 'Start: {topic}', { topic: upNext.concept_name ?? humanize(upNext.concept_id) })}</Button></Link>
                ) : retakeTarget ? (
                  <Button size="lg" variant="accent" className="w-full sm:w-auto" icon={TrendingUp} loading={starting} onClick={() => retake(retakeTarget)}>{t('Take the skill check again')}</Button>
                ) : (
                  <Link to="/diagnostic/new"><Button size="lg" variant="accent" className="w-full sm:w-auto" icon={Brain}>{t('Start a skill check')}</Button></Link>
                )}
                {latest?.report_id && (
                  <Link to={`/report/${latest.report_id}`} className="inline-flex min-h-11 items-center justify-center gap-2 rounded-xl border border-white/50 px-4 text-sm font-semibold text-white hover:bg-white/10">
                    <FileText className="size-4" aria-hidden /> {t('View latest result')}
                  </Link>
                )}
                {(upNext || retakeTarget) && <Link to="/diagnostic/new" className="inline-flex items-center gap-1 self-center text-sm font-semibold text-white/90 underline-offset-4 hover:underline sm:self-auto">{t('or start a new skill check')} <ArrowRight className="size-4" /></Link>}
              </div>
            </div>
            <LevelBar activity={activity} />
          </div>
        </section>
      ) : (
        <PageHeader eyebrow="Student overview" title={name} subtitle={d.next_recommended_activity} />
      )}

      {!isSelf ? (
        <>
          {statsTiles}
          {!hasData ? (
            <Card><EmptyState icon={Brain} title="No assessments yet">Results, mastery charts and a study plan will appear here after the first diagnostic.</EmptyState></Card>
          ) : (
            <>
              <div className="grid grid-cols-1 gap-6 lg:grid-cols-5">{accuracyCard}{gapsCard}</div>
              {modulesCard}
              <div className="grid grid-cols-1 gap-6 lg:grid-cols-5">{masteryCard}{reportsCard}</div>
            </>
          )}
        </>
      ) : (
        <>
          <MyFollowups />
          <MyClassWork />
          {hasData && modulesCard}
          {hasData && modules.length === 0 && gaps.length > 0 && gapsCard}
          <Card className="animate-fade-up">
            <CardHeader icon={Trophy} title={t('Your badges')} subtitle={t('{n} of {total} unlocked', { n: earned, total: badgesFor(activity).length })} />
            <BadgeGrid activity={activity} />
          </Card>
          {hasData && (
            <details className="group overflow-hidden rounded-2xl border border-line bg-surface shadow-card">
              <summary className="flex list-none items-center justify-between gap-3 px-5 py-4 font-semibold transition hover:bg-surface-2 [&::-webkit-details-marker]:hidden">
                <span className="flex items-center gap-3"><span className="grid size-9 place-items-center rounded-xl bg-brand-50 text-brand-600 dark:bg-brand-500/15 dark:text-brand-300"><TrendingUp className="size-[18px]" /></span> {t('See my progress')}</span>
                <ChevronDown className="size-5 text-muted transition group-open:rotate-180" />
              </summary>
              <div className="space-y-6 border-t border-line bg-page/50 p-4 sm:p-5">
                {statsTiles}
                <div className="grid grid-cols-1 gap-6 lg:grid-cols-5">{accuracyCard}{reportsCard}</div>
                {masteryCard}
              </div>
            </details>
          )}
        </>
      )}
    </div>
  )
}

/** "2 of 5" as a small ring, beside the lessons heading. */
function LessonRing({ done, total }: { done: number; total: number }) {
  const r = 16
  const c = 2 * Math.PI * r
  const v = total ? done / total : 0
  return (
    <span className="relative grid size-11 place-items-center" role="img" aria-label={`${done}/${total}`}>
      <svg viewBox="0 0 40 40" className="size-11 -rotate-90" aria-hidden>
        <circle cx="20" cy="20" r={r} fill="none" stroke="var(--grid)" strokeWidth="4" />
        <circle cx="20" cy="20" r={r} fill="none" stroke="var(--status-good)" strokeWidth="4" strokeLinecap="round" strokeDasharray={c} strokeDashoffset={c * (1 - v)} className="transition-[stroke-dashoffset] duration-700" />
      </svg>
      <span className="absolute text-[11px] font-bold tabular">{done}/{total}</span>
    </span>
  )
}
