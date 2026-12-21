import clsx from 'clsx'
import { ArrowRight, ChevronDown, Award, Brain, CheckCircle2, ClipboardList, FileText, Flame, Layers, PlayCircle, Sparkles, Target, Trophy, TrendingDown, TrendingUp } from 'lucide-react'
import { useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { ApiError, post } from '../lib/api'
import { AccuracyTrend, MasteryBars } from '../components/charts'
import { BadgeGrid, LevelBar } from '../components/fun'
import { badgesFor, type Activity } from '../lib/fun'
import { useTutor } from '../components/Tutor'
import { MyClassWork } from '../components/Assignments'
import { MyFollowups } from '../components/Followups'
import { Button, Card, CardHeader, EmptyState, ErrorState, PageHeader, Pill, ProgressBar, RiskBadge, Spinner, StatTile } from '../components/ui'
import { useAuth } from '../lib/auth'
import { dateShort, greeting, humanize, pct } from '../lib/format'
import { useApi } from '../lib/hooks'
import { useT } from '../lib/i18n'
import type { Dashboard, Progress } from '../lib/types'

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
      const view = await post<{ session_id: string }>('/diagnostic/adaptive/start', { mode: target.mode, chapter_id: target.chapter_id, concept_id: target.concept_id, reassessment: true })
      navigate(`/test/adaptive/${view.session_id}`)
    } catch (e) {
      setStartError(e instanceof ApiError ? e.message : t('Could not start the retake'))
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
  const retakeTarget = d.next_action?.type === 'reassess' ? d.next_action : null
  // A student sees their next 3 unfinished lessons (or the last 3 if all are done); the rest are one tap away.
  const unfinished = modules.map((m, i) => (m.status !== 'completed' ? i : -1)).filter((i) => i >= 0)
  const shownLessons = new Set(unfinished.length ? unfinished.slice(0, 3) : modules.map((_, i) => i).slice(-3))

  const statsTiles = (
    <div className="grid grid-cols-2 gap-4 lg:grid-cols-4">
      <StatTile icon={ClipboardList} label={isSelf ? t('Skill checks') : 'Assessments'} value={d.total_assessments} sub={isSelf ? t(d.reassessment_count === 1 ? '{n} retake' : '{n} retakes', { n: d.reassessment_count }) : `${d.reassessment_count} reassessment${d.reassessment_count === 1 ? '' : 's'}`} />
      <StatTile icon={Target} tone="violet" label={isSelf ? t('Latest score') : 'Latest accuracy'} value={pct(p?.summary.latest_accuracy)}
        sub={p?.summary.accuracy_change != null ? t('{arrow} {n} pts since first', { arrow: p.summary.accuracy_change >= 0 ? '▲' : '▼', n: Math.abs(Math.round(p.summary.accuracy_change * 100)) }) : t('From the latest result')} />
      <StatTile icon={Award} tone="aqua" label={isSelf ? t('Topics mastered') : 'Concepts mastered'} value={`${p?.summary.mastered_concepts ?? 0}/${p?.summary.concepts_tracked ?? 0}`} sub={t('Mastered in your latest results')} />
      <StatTile icon={Flame} tone="orange" label={t('First-try practice')} value={pct(d.practice_stats.first_attempt_accuracy)} sub={t('{n} practice answers', { n: d.practice_stats.total_practice_attempts })} />
    </div>
  )
  const accuracyCard = (
    <Card className="min-w-0 lg:col-span-3">
      <CardHeader icon={TrendingUp} title={isSelf ? t('My scores') : 'Accuracy over time'} subtitle={isSelf ? t('Each dot is one skill check. Above the dashed line means mastered.') : 'Each point is one assessment. The dashed line marks mastery.'} />
      <div className="p-5 pt-3">{p && p.timeline.length > 0 ? <AccuracyTrend points={p.timeline} /> : prog.error ? <ErrorState error={prog.error} onRetry={prog.reload} /> : <Spinner />}</div>
    </Card>
  )
  const gapsCard = (
    <Card className={clsx('min-w-0', !isSelf && 'lg:col-span-2')}>
      <CardHeader icon={Target} title={isSelf ? t('Topics to practise') : 'Focus areas'} subtitle={isSelf ? t('Practise these to unlock the topics that come next.') : 'Fix these first: they block later topics.'} />
      <div className="space-y-2 p-5 pt-4">
        {gaps.length === 0 ? (
          <div className="rounded-xl bg-emerald-50 p-4 text-center dark:bg-emerald-500/10"><p className="text-2xl">🏆</p><p className="mt-1 text-sm font-medium">{t('No open gaps — amazing work!')}</p><p className="text-xs text-[var(--text-secondary)]">{t('Try another chapter to keep levelling up.')}</p></div>
        ) : (
          gaps.slice(0, 5).map((g) => (
            <div key={g} className="flex items-center justify-between gap-2 rounded-xl border border-black/[0.06] p-3 dark:border-white/10">
              <div className="min-w-0">
                <p className="truncate text-sm font-medium">{conceptName(g)}</p>
                {d.prerequisite_gaps.includes(g) && <Pill className="mt-1">{isSelf ? t('Unlocks later topics') : 'Prerequisite gap'}</Pill>}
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
  const modulesCard = (
    <Card>
      <CardHeader icon={Layers} title={isSelf ? t('My lessons') : 'Learning modules'} subtitle={isSelf ? (modules.length ? t('{done} of {total} done · do them in order', { done: modulesDone, total: modules.length }) : t('Picked for you from your last skill check')) : modules.length ? `${modulesDone} of ${modules.length} completed · recommended from the latest diagnostic, foundations first` : 'Recommended from the latest diagnostic'} />
      {modules.length === 0 ? (
        <p className="p-5 pt-3 text-sm text-[var(--text-secondary)]">{isSelf ? t('No lessons needed right now. You know everything from your last skill check!') : 'No modules are needed right now — nothing in the latest diagnostic needs fixing.'}</p>
      ) : (
        <ul className="grid gap-3 p-5 pt-3 sm:grid-cols-2 xl:grid-cols-3">
          {modules.map((m, i) => ({ m, i })).filter(({ i }) => !isSelf || allLessons || shownLessons.has(i)).map(({ m, i }) => (
            <li key={m.module_id} className={m.status === 'completed' ? 'rounded-xl border border-emerald-500/30 bg-emerald-50/60 p-3 dark:bg-emerald-500/10' : 'rounded-xl border border-black/[0.06] p-3 transition hover:-translate-y-0.5 hover:shadow-md dark:border-white/10'}>
              <div className="flex items-start justify-between gap-2">
                <p className="text-sm font-medium"><span className="mr-1.5 text-[var(--text-secondary)]">{i + 1}.</span>{m.concept_name ?? humanize(m.concept_id)}</p>
                {m.status === 'completed' && <CheckCircle2 className="size-4 shrink-0 text-[var(--status-good)]" aria-label={t('Completed')} />}
              </div>
              <div className="mt-1.5 flex flex-wrap gap-1">
                <Pill>{m.status === 'completed' ? t('Completed') : m.status === 'in_progress' ? t('In progress') : t('Not started')}</Pill>
                {m.is_additional ? <Pill>{t('Extra support')}</Pill> : m.is_prerequisite && <Pill>{isSelf ? t('Building block') : 'Foundation'}</Pill>}
              </div>
              <ProgressBar value={m.progress_percent / 100} className="mt-3 h-1.5" color={m.status === 'completed' ? 'var(--status-good)' : undefined} label={t('{topic} progress', { topic: m.concept_name ?? m.concept_id })} />
              {isSelf && m.status !== 'completed' && <Link to={`/practice?concept=${encodeURIComponent(m.concept_id)}`} className="mt-3 inline-flex items-center gap-1 text-xs font-medium text-brand-600 hover:underline dark:text-brand-300">{m.status === 'in_progress' ? t('Continue') : t('Start')} <ArrowRight className="size-3" /></Link>}
            </li>
          ))}
        </ul>
      )}
      {isSelf && modules.length > shownLessons.size && (
        <div className="px-5 pb-4"><button className="text-sm font-medium text-brand-600 hover:underline dark:text-brand-300" onClick={() => setAllLessons(!allLessons)}>{allLessons ? t('Show fewer') : t('Show all {n} lessons', { n: modules.length })}</button></div>
      )}
    </Card>
  )
  const masteryCard = (
    <Card className={clsx('min-w-0', !isSelf && 'lg:col-span-3')}>
      <CardHeader icon={Award} title={isSelf ? t('Topic by topic') : 'Concept mastery'} subtitle={isSelf ? t('Your latest score in each topic') : 'Latest score for every concept assessed'} />
      <div className="p-5 pt-3">
        {p && p.concepts.length > 0 ? <MasteryBars items={p.concepts.map((c) => ({ name: c.concept_name, score: c.latest, status: c.points.at(-1)?.status }))} /> : prog.error ? <ErrorState error={prog.error} onRetry={prog.reload} /> : p ? <p className="text-sm text-[var(--text-secondary)]">{t('Nothing checked yet.')}</p> : <Spinner />}
      </div>
    </Card>
  )
  const reportsCard = (
    <Card className="min-w-0 lg:col-span-2">
      <CardHeader icon={FileText} title={isSelf ? t('My results') : 'Reports'} subtitle={isSelf ? t('Tap one to see it') : 'Tap one to see the full diagnosis'} />
      <ul className="divide-y divide-black/5 p-2 dark:divide-white/5">
        {timeline.map((r, i) => ({ r, prev: timeline[i - 1] })).reverse().slice(0, 6).map(({ r, prev }) => (
          <li key={r.report_id}>
            <Link to={`/report/${r.report_id}`} className="flex items-center justify-between gap-3 rounded-xl px-3 py-3 hover:bg-black/[0.03] dark:hover:bg-white/[0.04]">
              <div>
                <p className="text-sm font-medium">{isSelf ? (r.is_reassessment ? t('Retake') : t('Skill check')) : r.is_reassessment ? 'Reassessment' : 'Diagnostic'} · {pct(r.accuracy)}</p>
                <p className="text-xs text-[var(--text-secondary)]">{dateShort(r.date)} · {t(r.questions === 1 ? '{n} question' : '{n} questions', { n: r.questions ?? 0 })}{r.subject ? ` · ${r.subject}` : ''}</p>
              </div>
              <div className="flex items-center gap-2">
                {isSelf ? (prev && r.accuracy != null && prev.accuracy != null && r.accuracy !== prev.accuracy && (r.accuracy > prev.accuracy
                  ? <span className="inline-flex items-center gap-1 rounded-full bg-emerald-50 px-2 py-0.5 text-xs font-medium text-emerald-700 dark:bg-emerald-500/10 dark:text-emerald-300"><TrendingUp className="size-3" aria-hidden /> +{Math.round((r.accuracy - prev.accuracy) * 100)}</span>
                  : <span className="inline-flex items-center gap-1 rounded-full bg-black/[0.05] px-2 py-0.5 text-xs font-medium text-[var(--text-secondary)] dark:bg-white/10"><TrendingDown className="size-3" aria-hidden /> {Math.round((r.accuracy - prev.accuracy) * 100)}</span>))
                  : <RiskBadge level={r.risk_level} />}
                <ArrowRight className="size-4 text-[var(--text-secondary)]" /></div>
            </Link>
          </li>
        ))}
      </ul>
      {latest && <p className="px-5 pb-4 text-xs text-[var(--text-secondary)]">{t('Latest: {date}', { date: dateShort(latest.date) })}</p>}
    </Card>
  )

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
            {!hasData ? t('Start with a quick skill check. It shows what you already know and what to learn next. No marks, no pressure.')
              : upNext ? t('Here is your next lesson. A few minutes a day makes a big difference.')
              : retakeTarget ? t('You finished your lessons. Take the skill check again to see how much you have improved!')
              : t('Great work! Pick a new chapter to keep levelling up.')}
          </p>
          {startError && <p className="mt-2 text-sm text-white" role="alert">{startError}</p>}
          <div className="mt-5 flex flex-wrap items-center gap-x-4 gap-y-3">
            {upNext ? (
              <Link to={`/practice?concept=${encodeURIComponent(upNext.concept_id)}`}><Button size="lg" variant="ghost" className="bg-amber-300 text-amber-950 shadow-md shadow-amber-900/20 hover:bg-amber-200 dark:hover:bg-amber-200" icon={PlayCircle}>{t(upNext.status === 'in_progress' ? 'Continue: {topic}' : 'Start: {topic}', { topic: upNext.concept_name ?? humanize(upNext.concept_id) })}</Button></Link>
            ) : retakeTarget ? (
              <Button size="lg" variant="ghost" className="bg-amber-300 text-amber-950 shadow-md shadow-amber-900/20 hover:bg-amber-200 dark:hover:bg-amber-200" icon={TrendingUp} loading={starting} onClick={() => retake(retakeTarget)}>{t('Take the skill check again')}</Button>
            ) : (
              <Link to="/diagnostic/new"><Button size="lg" variant="ghost" className="bg-amber-300 text-amber-950 shadow-md shadow-amber-900/20 hover:bg-amber-200 dark:hover:bg-amber-200" icon={Brain}>{t('Start a skill check')}</Button></Link>
            )}
            {(upNext || retakeTarget) && <Link to="/diagnostic/new" className="text-sm font-medium text-white/90 underline-offset-4 hover:underline">{t('or start a new skill check')}</Link>}
          </div>
          </div>
          <LevelBar activity={activity} className="relative" />
        </div>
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
              <div className="grid gap-6 lg:grid-cols-5">{accuracyCard}{gapsCard}</div>
              {modulesCard}
              <div className="grid gap-6 lg:grid-cols-5">{masteryCard}{reportsCard}</div>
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
            <details className="group rounded-2xl border border-black/[0.06] bg-[var(--surface-1)] dark:border-white/10">
              <summary className="flex cursor-pointer list-none items-center justify-between gap-3 px-5 py-4 font-semibold [&::-webkit-details-marker]:hidden">
                <span className="flex items-center gap-2"><TrendingUp className="size-4 text-brand-600 dark:text-brand-300" /> {t('See my progress')}</span>
                <ChevronDown className="size-4 transition group-open:rotate-180" />
              </summary>
              <div className="space-y-6 border-t border-black/5 p-4 sm:p-5 dark:border-white/10">
                {statsTiles}
                <div className="grid gap-6 lg:grid-cols-5">{accuracyCard}{reportsCard}</div>
                {masteryCard}
              </div>
            </details>
          )}
        </>
      )}
    </div>
  )
}
