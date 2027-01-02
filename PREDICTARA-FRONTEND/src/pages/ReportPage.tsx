import { ReasoningReview } from '../components/ReasoningReview'
import { RetentionList } from '../components/RetentionList'
import { LearningMap } from '../components/LearningMap'
import { CreativeTask } from '../components/CreativeTask'
import clsx from 'clsx'
import { BookOpenCheck, Camera, Printer, CheckCircle2, ChevronDown, CircleAlert, Clock, FileText, GitBranch, Hourglass, ListChecks, MessageSquareText, PartyPopper, Route, Sparkles, Star, TrendingUp, XCircle } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import { Link, useLocation, useNavigate, useParams } from 'react-router-dom'
import { ImpactBars, ScoreRing } from '../components/charts'
import { practiceSteps, selectionReasons } from '../lib/diagnosis'
import { CognitiveProfile } from '../components/CognitiveProfile'
import { Findings, TeacherFocus, EvidenceStrength } from '../components/TeacherFocus'
import { ReportFollowups } from '../components/Followups'
import { useTutor } from '../components/Tutor'
import { ConfettiLayer } from '../components/fun'
import { resultHeadline, useConfetti } from '../lib/fun'
import { Alert, Button, Card, CardHeader, ErrorState, IconChip, Markdown, MasteryBadge, PageHeader, Pill, ProgressBar, RiskBadge, Segmented, Spinner, Textarea } from '../components/ui'
import { ApiError, post } from '../lib/api'
import { useAuth } from '../lib/auth'
import { dateTime, ERROR_LABELS, humanize } from '../lib/format'
import { useApi } from '../lib/hooks'
import { useT } from '../lib/i18n'
import type { Diagnosis, GradedItem, PipelineResponse, Report } from '../lib/types'

const REPORT_TABS = [
  { key: 'student_report', label: 'For the student' },
  { key: 'parent_report', label: 'For parents' },
  { key: 'teacher_report', label: 'For teachers' },
  { key: 'admin_summary', label: 'Admin summary' },
] as const

export default function ReportPage() {
  const { reportId } = useParams()
  const { user } = useAuth()
  const location = useLocation()
  const state = location.state as { result?: PipelineResponse } | null
  const { data: r, error, loading, reload } = useApi<Report>(`/report/${reportId}`)
  const tutor = useTutor()
  const { t } = useT()
  const [tab, setTab] = useState<string | null>(null)
  const [remarks, setRemarks] = useState('')
  const [approving, setApproving] = useState(false)
  const [approveError, setApproveError] = useState<string | null>(null)
  const [retaking, setRetaking] = useState(false)
  const [openEvidence, setOpenEvidence] = useState<string | null>(null)
  const [allAnswers, setAllAnswers] = useState(false)
  const navigate = useNavigate()
  const { pieces: confettiPieces, burst } = useConfetti()
  const celebrated = useRef(false)
  // Printing opens every folded section, so the paper copy has everything.
  const [printing, setPrinting] = useState(false)
  useEffect(() => {
    const before = () => setPrinting(true)
    const after = () => setPrinting(false)
    window.addEventListener('beforeprint', before)
    window.addEventListener('afterprint', after)
    return () => { window.removeEventListener('beforeprint', before); window.removeEventListener('afterprint', after) }
  }, [])

  useEffect(() => {
    if (r?.id === reportId && (location.hash === '#create' || location.hash === '#reasoning')) {
      document.getElementById(location.hash.slice(1))?.scrollIntoView?.({block: 'start'})
    }
  }, [location.hash, r?.id, reportId])

  // Right after a student submits: a burst of confetti for a strong result or a measured improvement.
  useEffect(() => {
    if (!r || r.risk_prediction?.needs_recheck || celebrated.current || !state?.result || user!.id !== r.student_id) return
    celebrated.current = true
    const improved = r.learning_impact.some((i) => !i.is_projected && i.independent_improvement === true)
    if ((r.evidence_summary?.accuracy ?? 0) >= 0.7 || improved) burst(130)
  }, [r, state, user, burst])

  if (loading && !r) return <Spinner label={t('Loading report…')} />
  if (error) return <ErrorState error={error} onRetry={reload} />
  if (!r) return null

  const isStaff = user!.role === 'TEACHER' || user!.role === 'ADMIN'
  const ev = r.evidence_summary ?? {}
  const comprehensive = r.cognitive_profile?.comprehensive
  const tabs = REPORT_TABS.filter((tb) => r[tb.key])
  const activeTab = tab ?? tabs[0]?.key
  const errors = Object.entries(ev.error_distribution ?? {}).sort((a, b) => b[1] - a[1])
  const measured = r.learning_impact.some((i) => !i.is_projected) && !r.risk_prediction?.needs_recheck && !r.cognitive_profile?.session_quality?.doubtful
  // Saved with the report, so the review is still here after a reload or when opened later.
  const graded = r.graded_items?.length ? r.graded_items : state?.result?.graded_items ?? []
  const isOwner = user!.id === r.student_id
  const stripTag = (p: string) => p.replace(/^\[[^\]]+\]\s*/, '')
  const headline = resultHeadline(ev.accuracy ?? 0)
  const recheck = r.risk_prediction?.needs_recheck || r.cognitive_profile?.session_quality?.doubtful
  const strengths = recheck ? [] : r.diagnoses_matrix.filter((d) => d.status === 'mastered')
  const improvedConcepts = r.learning_impact.filter((i) => !i.is_projected && i.independent_improvement === true)

  async function retake(topic?: string) {
    if (!r || (!topic && !r.retake) || retaking) return
    setApproveError(null)
    const target = topic ? { mode: 'concept', concept_id: topic } : r.retake
    setRetaking(true)
    try {
      const view = await post<{ session_id: string }>('/diagnostic/adaptive/start', { ...target, grade: r.grade_level ?? 6, subject: r.subject ?? 'Mathematics', reassessment: true, difficulty: 'mixed' })
      navigate(`/test/adaptive/${view.session_id}`)
    } catch (e) {
      setApproveError(e instanceof ApiError ? e.message : t('Could not start the retake'))
      setRetaking(false)
    }
  }

  async function approve() {
    setApproving(true)
    setApproveError(null)
    try {
      await post(`/moderator/approve/${r!.id}`, { teacher_remarks: remarks || undefined })
      reload()
    } catch (e) {
      setApproveError(e instanceof ApiError ? e.message : 'Approval failed')
    } finally {
      setApproving(false)
    }
  }

  return (
    // Flex column so the student's own view can move the detailed topic breakdown to the end (CSS order).
    <div className="print-area flex flex-col gap-6">
      <PageHeader
        eyebrow={`${r.subject ?? (isOwner ? t('Skill check') : t('Diagnostic'))}${r.grade ? ` · ${r.grade}` : ''}`}
        title={isOwner ? headline.title : t("{name}'s diagnostic", { name: r.student_name })}
        subtitle={isOwner ? <>{headline.sub} <span className="whitespace-nowrap text-xs">· {t('Completed {date}', { date: dateTime(r.created_at) })}</span></> : t('Completed {date}', { date: dateTime(r.created_at) })}
        action={<div className="flex flex-wrap items-center gap-2"><Button size="sm" variant="secondary" icon={Printer} className="no-print" onClick={() => { setPrinting(true); setAllAnswers(true); setTimeout(() => window.print(), 50) }}>{t('Print / Save as PDF')}</Button>{!isOwner && !recheck && <RiskBadge level={r.risk_prediction?.overall_risk_level} />}
          {r.moderator_status === 'PENDING_REVIEW' ? <Pill tone="warning"><Hourglass className="mr-1 size-3" /> {t('Awaiting teacher review')}</Pill>
            : r.moderator_status === 'APPROVED' ? <Pill tone="success"><CheckCircle2 className="mr-1 size-3" /> {t('Reviewed by teacher')}</Pill> : null}</div>}
      />

      {recheck && <Alert tone="warning">{t('A recheck is needed. Keep this score as a snapshot and try the topics again without hints before drawing conclusions.')}</Alert>}
      {graded.some(g => g.validation_issue) && <Alert tone="warning">
        {t('A question needs teacher review. The original score is unchanged.')}
        {graded.map((g,i) => g.validation_issue && <p key={i}>Q{i+1} · {g.validation_issue}</p>)}
      </Alert>}
      {isOwner && approveError && <Alert tone="error">{approveError}</Alert>}
      <ConfettiLayer pieces={confettiPieces} />

      {isOwner && improvedConcepts.length > 0 && (
        <div className="relative flex animate-pop items-center gap-4 overflow-hidden rounded-2xl bg-gradient-to-r from-emerald-500 to-teal-600 p-5 text-white shadow-lg shadow-emerald-600/20">
          <span className="pointer-events-none absolute -right-8 -top-10 size-36 rounded-full bg-white/10" aria-hidden />
          <span className="grid size-12 shrink-0 place-items-center rounded-2xl bg-white/15"><PartyPopper className="size-7" /></span>
          <div className="relative min-w-0">
            <p className="text-lg font-bold">{t(improvedConcepts.length === 1 ? 'You improved in {n} topic since last time!' : 'You improved in {n} topics since last time!', { n: improvedConcepts.length })}</p>
            <p className="text-sm text-white/90">{improvedConcepts.slice(0, 4).map((i) => `${i.concept_name} +${Math.round((i.mastery_after - i.mastery_before) * 100)}`).join(' · ')}</p>
          </div>
        </div>
      )}

      {/* Score hero */}
      <Card className="relative grid grid-cols-1 items-center gap-6 overflow-hidden p-5 sm:p-7 md:grid-cols-[auto_minmax(0,1fr)]">
        <span className="pointer-events-none absolute -left-16 -top-16 size-56 rounded-full bg-brand-500/[0.07] blur-2xl" aria-hidden />
        <div className="relative justify-self-center"><ScoreRing value={ev.accuracy ?? 0} label={comprehensive ? t('MCQs') : isOwner ? t('score') : t('accuracy')} /></div>
        {isOwner ? (
          <div className="relative space-y-2 text-center md:text-left">
            <p className="text-2xl font-bold tabular sm:text-3xl">{t('{right} of {total} right', { right: ev.correct_answers ?? 0, total: ev.total_questions ?? 0 })}</p>
            <p className="text-sm text-muted">{r.prescription.length > 0 ? t(r.prescription.length === 1 ? 'Your path below shows the {n} topic to practise next, in order.' : 'Your path below shows the {n} topics to practise next, in order.', { n: r.prescription.length }) : t('Review your answers or try another skill check.')}</p>
            {(ev.changed_to_correct ?? 0) > 0 && <p className="text-sm text-muted">{t(ev.changed_to_correct === 1 ? 'You fixed {n} answer by checking your work. Nice!' : 'You fixed {n} answers by checking your work. Nice!', { n: ev.changed_to_correct ?? 0 })}</p>}
          </div>
        ) : (
        <div className="relative min-w-0 space-y-4">
          <div className="grid grid-cols-3 gap-2 sm:gap-3">
            <div className="rounded-xl bg-surface-2 p-3 ring-1 ring-inset ring-line"><p className="text-xl font-bold tabular sm:text-2xl">{ev.correct_answers ?? 0}/{ev.total_questions ?? 0}</p><p className="text-xs text-muted">{t('correct')}</p></div>
            <div className="rounded-xl bg-surface-2 p-3 ring-1 ring-inset ring-line"><p className="text-xl font-bold tabular sm:text-2xl">{ev.avg_time_per_question ?? 0}s</p><p className="text-xs text-muted">{t('avg per question')}</p></div>
            <div className="rounded-xl bg-surface-2 p-3 ring-1 ring-inset ring-line"><p className="text-xl font-bold tabular sm:text-2xl">{ev.total_answer_revisions ?? 0}</p><p className="text-xs text-muted">{t('answer changes')}</p></div>
          </div>
          {ev.first_attempt_accuracy != null && (
            <p className="text-sm text-muted">
              {t('First attempts:')} <strong className="text-ink">{ev.first_attempt_correct ?? 0}/{ev.total_questions ?? 0}</strong> {t('right the first time')}
              {(ev.changed_to_correct ?? 0) > 0 && <> · {t('{n} corrected after a change of mind', { n: ev.changed_to_correct ?? 0 })}</>}
              {(ev.changed_to_incorrect ?? 0) > 0 && <> · {t('{n} changed away from the right answer', { n: ev.changed_to_incorrect ?? 0 })}</>}
            </p>
          )}
          {errors.length > 0 && (
            <div>
              <p className="mb-2 text-xs font-semibold uppercase tracking-wider text-muted">{t('Mistake patterns')}</p>
              <div className="flex flex-wrap gap-2">
                {errors.map(([k, v]) => <Pill key={k} tone="danger">{ERROR_LABELS[k] ?? humanize(k)} × {v}</Pill>)}
              </div>
            </div>
          )}
          {r.risk_prediction?.longitudinal_trajectory_note && <p className="text-sm text-muted">{r.risk_prediction.longitudinal_trajectory_note}</p>}
        </div>
        )}
      </Card>

      {comprehensive && <Card className="space-y-2 p-5">
        <h2 className="text-lg font-bold">{t('Combined score')} · {comprehensive.percent == null ? t('Pending') : comprehensive.percent + '%'}</h2>
        <p className="text-sm text-muted">{t('Multiple choice counts for 95% and written work counts for 5%.')}</p>
        {comprehensive.percent == null && <a href="#create" className="block text-sm font-semibold text-brand-700 dark:text-brand-300">
          {r.creative_task?.answer ? t('Submitted for teacher review') : t('Open task')}
        </a>}
      </Card>}
      {r.reasoning && <ReasoningReview key={'steps' + r.id} report={r} teacher={isStaff && !isOwner} refresh={reload} />}
      <CreativeTask key={r.id} report={r} teacher={isStaff && !isOwner} student={isOwner} refresh={reload} />
      {!!r.chapter_results?.length && <Card className="p-5">
        <h2 className="font-semibold">{t('Results by chapter')}</h2>
        <p className="mt-1 text-sm text-muted">{t('Each score covers only the questions in this test.')}</p>
        <ul className="mt-3 divide-y divide-line">
          {r.chapter_results.map(c => <li key={c.id} className="flex flex-wrap items-center justify-between gap-2 py-3 text-sm">
            <span className="min-w-40 flex-1">{c.number}. {c.name}</span>
            <span className="text-right"><strong>{c.total ? t('{right} of {total} right', { right: c.correct, total: c.total }) : t('No answers')}</strong>
              {c.unsure > 0 && <span className="block text-xs text-muted">{t('{n} unsure', { n: c.unsure })}</span>}</span>
          </li>)}
        </ul>
      </Card>}

      {!isOwner && <TeacherFocus report={r} isStaff={isStaff} onChanged={reload} />}

      {!isOwner && (r.followups?.length ?? 0) > 0 && <ReportFollowups items={r.followups!} />}

      {r.learning_difficulty_note && (
        <Card className="flex gap-3 p-5">
          <IconChip icon={MessageSquareText} tone="brand" />
          <div className="min-w-0">
            <p className="text-sm font-semibold">{isOwner ? t('What you told us you find tricky') : t('What the student says they find tricky')}</p>
            <p className="mt-1 whitespace-pre-wrap text-sm text-muted">{r.learning_difficulty_note}</p>
          </div>
        </Card>
      )}

      {isOwner && !r.awaiting_review && <Findings items={ev.key_findings ?? []} forStudent />}

      {isOwner && strengths.length > 0 && (
        <Card className="flex flex-wrap items-center gap-3 border-amber-400/30 bg-gradient-to-r from-amber-50 to-transparent p-5 dark:from-amber-500/10">
          <span className="grid size-10 shrink-0 place-items-center rounded-xl bg-gradient-to-br from-amber-400 to-orange-500 text-white"><Star className="size-5" /></span>
          <div className="min-w-0 flex-1">
            <p className="font-semibold">{t('What you’ve nailed')}</p>
            <div className="mt-2 flex flex-wrap gap-1.5">{strengths.map((d) => <span key={d.concept_id} className="inline-flex items-center gap-1 rounded-full bg-white px-2.5 py-1 text-xs font-semibold shadow-sm ring-1 ring-amber-400/30 dark:bg-white/10"><Star className="size-3 fill-amber-400 text-amber-400" aria-hidden /> {d.concept_name}</span>)}</div>
          </div>
        </Card>
      )}

      {r.learning_history && <LearningMap key={r.id} history={r.learning_history} isOwner={isOwner} />}
      {!!r.retention?.length && <RetentionList items={r.retention} canStart={isOwner} reportId={r.id} />}
      {r.cognitive_profile && <CognitiveProfile profile={r.cognitive_profile} isOwner={isOwner} />}

      {/* Diagnosis per concept */}
      <details className={clsx('group', isOwner && 'order-1')} open={printing || !isOwner || undefined}>
        <summary className={clsx('mb-3 flex list-none items-center justify-between gap-3 text-lg font-semibold [&::-webkit-details-marker]:hidden', isOwner && 'cursor-pointer rounded-2xl border border-line bg-surface px-5 py-4 shadow-card transition hover:border-line-strong')}>
          {isOwner ? t('See topic by topic') : t('Concept by concept')}
          {isOwner && <ChevronDown className="size-4 text-muted transition group-open:rotate-180" />}
        </summary>
        <p className="mb-4 text-sm text-muted">{t('Confidence reflects how many answers support the finding and how consistent they are. It is not a probability.')}</p>
        <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
          {r.diagnoses_matrix.map((d) => (
            <Card key={d.concept_id} className="avoid-break p-5 animate-fade-up">
              <div className="flex items-start justify-between gap-3">
                <div className="min-w-0">
                  <p className="font-semibold">{d.concept_name}</p>
                  <div className="mt-1.5 flex flex-wrap gap-1.5">{d.gap_status && d.mastery_label ? <Pill tone={d.status === 'mastered' ? 'success' : 'neutral'}>{t(d.mastery_label)}</Pill> : d.status === 'mastered' ? <Pill tone="success">{t('On track this time')}</Pill> : d.status === 'weak' && d.evidence_level === 'limited' ? <Pill tone="warning">{t('Check again')}</Pill> : <MasteryBadge status={d.status} />}{d.prerequisite_gap && <Pill tone="warning">{isOwner ? t('Needed for later topics') : t('Blocks later topics')}</Pill>}{d.persistent_gap && <Pill tone="danger">{t('Still open after practice')}</Pill>}</div>
                </div>
                <div className="shrink-0 text-right">
                  <p className="text-lg font-bold tabular sm:text-xl">{t('{right} of {n} right', { right: Math.round(d.accuracy * d.supporting_question_ids.length), n: d.supporting_question_ids.length })}</p>
                  <EvidenceStrength diagnosis={d} />
                  <p className="text-xs text-muted">{t('{n} questions this time', { n: d.supporting_question_ids.length })}</p>
                </div>
              </div>
              <ProgressBar value={d.accuracy} className="mt-3" label={t('{name}: answers right', { name: d.concept_name })} />
              <p className="mt-3 text-sm text-muted">{d.reason}</p>
              {isStaff && d.gap_status && <p className="mt-2 text-xs text-muted">
                {d.gap_status !== 'none' && (d.gap_status === 'confirmed' ? 'Confirmed gap · ' : 'Possible gap · ')}
                Mastery threshold {Math.round((d.mastery_threshold ?? 0.75) * 100)}% · {d.threshold_source === 'teacher_calibrated' ? 'Teacher-calibrated' : 'Default'}
              </p>}
              {isOwner && (d.status !== 'mastered' || recheck || d.evidence_level === 'limited') &&
                <Button className="mt-3 no-print" size="sm" variant="soft" disabled={retaking} onClick={() => retake(d.concept_id)}>{t('Recheck this topic')}</Button>}
              <div className="mt-3 flex flex-wrap items-center gap-x-3 gap-y-2 text-xs text-muted">
                <span className="flex items-center gap-1"><Clock className="size-3" /> {t('{s}s avg', { s: d.avg_time_seconds })}</span>
                <span>{t('{n}% correct', { n: Math.round(d.accuracy * 100) })}</span>
                {d.first_attempt_accuracy != null && d.first_attempt_accuracy !== d.accuracy && <span>{t('{n}% first try', { n: Math.round(d.first_attempt_accuracy * 100) })}</span>}
                <button type="button" className="ml-auto inline-flex min-h-8 items-center gap-1 rounded-full bg-brand-50 px-2.5 font-semibold text-brand-700 transition hover:bg-brand-100 dark:bg-brand-500/15 dark:text-brand-200 dark:hover:bg-brand-500/25" onClick={() => tutor.open({ concept_id: d.concept_id, concept_name: d.concept_name, starter: t('Help me understand {name}', { name: d.concept_name }) })}>
                  <Sparkles className="size-3" /> {t('Ask tutor')}
                </button>
              </div>
              <ConceptEvidence d={d} items={graded.filter((g) => g.concept_id === d.concept_id)} open={printing || openEvidence === d.concept_id} onToggle={() => setOpenEvidence(openEvidence === d.concept_id ? null : d.concept_id)} isStaff={isStaff} />
            </Card>
          ))}
        </div>
      </details>

      <div className={clsx('grid grid-cols-1 gap-6', !isOwner && measured && 'lg:grid-cols-2')}>
        {/* Recovery path */}
        <Card>
          <CardHeader icon={Route} title={isOwner ? t('Your path forward') : t('Recovery path')} subtitle={isOwner ? t('Step by step: foundations first, then the topics they unlock') : t('Foundations first, then the topics they unlock')} />
          <ol className="relative space-y-4 p-5 pt-4">
            {r.prescription.length === 0 && <p className="text-sm text-muted">{t('No practice assigned. Recheck later to see what you remember.')}</p>}
            {isOwner && r.retake && (r.prescription.length > 0 || recheck) && (
              <li className="order-last flex flex-wrap items-center justify-between gap-3 rounded-xl bg-surface-2 p-3 text-sm ring-1 ring-inset ring-line">
                <span className="text-muted">{t("Finished practising? Take this skill check again to see how much you've improved.")}</span>
                <Button size="sm" icon={TrendingUp} loading={retaking} onClick={() => retake()}>{t('Retake')}</Button>
              </li>
            )}
            {r.prescription.map((p, i) => (
              <li key={p.concept_id} className="relative flex gap-4">
                {i < r.prescription.length - 1 && <span className="absolute left-4 top-9 h-[calc(100%-12px)] w-0.5 rounded-full bg-line" aria-hidden />}
                <span className={clsx('z-10 grid size-8 shrink-0 place-items-center rounded-full text-sm font-bold text-white shadow-sm', p.is_prerequisite_gap ? 'bg-gradient-to-br from-brand-600 to-violet-600' : 'bg-brand-500')}>{p.step_number}</span>
                <div className="min-w-0 flex-1">
                  <p className="font-semibold">{p.concept_name}{p.is_additional && <Pill tone="info" className="ml-2">{t('Extra support')}</Pill>}</p>
                  <p className="text-sm text-muted">{isOwner ? (p.is_prerequisite_gap ? t('Building block') : t('Practice')) : p.is_prerequisite_gap ? t('Prerequisite foundation') : t('Core practice')} · {t('{n} min', { n: p.recommended_duration_mins })}</p>
                  {p.learning_objective && <p className="mt-2 text-sm font-medium">{p.learning_objective}</p>}
                  {!!p.suggested_actions?.length && <ul className="mt-1 list-disc space-y-1 pl-4 text-sm text-muted">
                    {p.suggested_actions.map(a => <li key={a}>{t(practiceSteps[a] ?? a)}</li>)}
                  </ul>}
                  {p.reason && <p className="mt-0.5 text-xs text-muted">{p.reason}</p>}
                </div>
                {user!.id === r.student_id && <Link to={`/practice?concept=${encodeURIComponent(p.concept_id)}`} className="shrink-0"><Button size="sm" variant="soft" icon={BookOpenCheck}>{t('Practice')}</Button></Link>}
              </li>
            ))}
          </ol>
        </Card>

        {/* Impact */}
        {/* Only measured change (a retake against the earlier report): a projection would be a guess drawn as data. */}
        {!isOwner && measured && <Card>
          <CardHeader icon={TrendingUp} title={t('Measured improvement')} subtitle={t('Compared with the previous diagnostic')} />
          <div className="p-5 pt-3"><ImpactBars items={r.learning_impact.filter((i) => !i.is_projected)} /></div>
        </Card>}
      </div>

      {/* Narrative reports */}
      <Card>
        <CardHeader icon={FileText} title={isOwner ? t('Your report') : t('AI insight reports')} subtitle={isStaff ? 'Generated by Gemini (or a template if AI is unavailable)' : undefined} />
        <div className="p-5 pt-4">
          {r.awaiting_review && !isStaff ? (
            <Alert tone="info">{isOwner ? t('Your teacher is checking this report. It will appear here soon. Your score and path above are ready now.') : t("A teacher is reviewing this diagnosis. The written report will appear here once it's approved — the scores and recovery path above are ready now.")}</Alert>
          ) : tabs.length === 0 ? (
            <p className="text-sm text-muted">{t('No written report.')}</p>
          ) : (
            <>
              {tabs.length > 1 && (
                <Segmented className="no-print mb-4" label={t('Report for')} value={activeTab ?? ''} onChange={setTab} options={tabs.map((tb) => ({ value: tb.key, label: t(tb.label) }))} />
              )}
              <Markdown>{(activeTab && r[activeTab as keyof Report]) as string}</Markdown>
            </>
          )}
          {r.teacher_remarks && <div className="mt-4"><Alert tone="success"><strong>{t("Teacher's note:")}</strong> {r.teacher_remarks}</Alert></div>}
        </div>
      </Card>

      {/* Rough work read by Gemini (staff) */}
      {isStaff && (ev as { rough_work?: { question_id: string; transcription: string; first_mistake?: string }[] }).rough_work?.length ? (
        <Card>
          <CardHeader icon={Camera} title="Rough work (read by AI)" subtitle="Transcribed from the student's photos" />
          <ul className="space-y-3 p-5 pt-4">
            {(ev as { rough_work: { question_id: string; transcription: string; first_mistake?: string }[] }).rough_work.map((rw) => (
              <li key={rw.question_id} className="rounded-xl bg-surface-2 p-3 text-sm">
                <p className="font-mono text-xs text-muted">{rw.question_id}</p>
                <pre className="mt-1 whitespace-pre-wrap font-mono">{rw.transcription}</pre>
                {rw.first_mistake && <p className="mt-2"><strong>First mistake:</strong> {rw.first_mistake}</p>}
              </li>
            ))}
          </ul>
        </Card>
      ) : null}

      {/* Teacher approval */}
      {isStaff && r.moderator_status === 'PENDING_REVIEW' && (
        <Card className="space-y-3 p-5">
          <p className="font-semibold">Review &amp; dispatch</p>
          <Textarea placeholder="Optional note for the student and parents…" value={remarks} onChange={(e) => setRemarks(e.target.value)} />
          {approveError && <Alert tone="error">{approveError}</Alert>}
          <div className="flex justify-end"><Button icon={CheckCircle2} className="w-full sm:w-auto" loading={approving} onClick={approve}>Approve &amp; send to student</Button></div>
        </Card>
      )}

      {/* Answer review (right after submitting) */}
      {graded.length > 0 && (
        <Card>
          <CardHeader icon={ListChecks} title={isOwner ? t('Check your answers') : t('Answer review')} subtitle={isOwner ? (allAnswers ? t('Tap Explain on any you got wrong') : t('The ones to fix. Tap Explain to see why.')) : t('What the student chose and why')} />
          <ul className="divide-y divide-line p-2">
            {graded.map((g, i) => ({ g, i })).filter(({ g }) => !isOwner || allAnswers || !g.is_correct).map(({ g, i }) => {
              const conceptName = g.concept_name ?? r.diagnoses_matrix.find((d) => d.concept_id === g.concept_id)?.concept_name ?? humanize(g.concept_id)
              return (
                <li key={g.question_id} className="flex gap-3 px-3 py-3">
                  {g.is_correct ? <CheckCircle2 className="mt-0.5 size-5 shrink-0 text-[var(--status-good)]" aria-label={t('Correct')} /> : <XCircle className="mt-0.5 size-5 shrink-0 text-[var(--status-critical)]" aria-label={t('Incorrect')} />}
                  <div className="min-w-0 flex-1 text-sm">
                    {isStaff && g.selection && <p className="mb-1 text-xs font-medium text-brand-700 dark:text-brand-300">
                      {selectionReasons[g.selection.reason] ?? 'Collect evidence'} · {g.selection.prior_answers} earlier answers on this topic
                    </p>}
                    {isStaff && g.bloom_level && <p className="mb-1 text-xs text-muted capitalize">{g.bloom_level} {g.bloom_source !== 'teacher' ? '(suggested)' : ''} · {g.difficulty} · {g.attempts} selection(s)</p>}
                    <p className="font-medium">{i + 1}. {g.prompt ? stripTag(g.prompt) : conceptName}{(g.unsure || g.hint_used) && <span className="ml-2 inline-flex gap-1 align-middle">{g.unsure && <Pill tone="warning">{t('Not sure')}</Pill>}{g.hint_used && <Pill tone="info">{t('Used a hint')}</Pill>}</span>}</p>
                    {g.selected_text && <p className="mt-1 text-muted">{isOwner ? t('Your answer') : t('Answer')}: {g.selected_text}{!g.is_correct && g.correct_text && <> · {t('Correct')}: <span className="text-ink">{g.correct_text}</span></>}</p>}
                    {g.first_selected_text && <p className="mt-1 text-xs text-muted">{t('First choice')}: {g.first_selected_text}</p>}
                    {!g.is_correct && g.rationale && <p className="mt-1 text-xs text-muted">{g.rationale}</p>}
                  </div>
                  {!g.is_correct && isOwner && (
                    <Button size="sm" variant="ghost" icon={Sparkles} onClick={() => tutor.open({ question_id: g.question_id, concept_id: g.concept_id, question_title: conceptName, selected_option_id: g.selected_option_id, report_id: r.id, starter: t('Why was my answer wrong?') })}>{t('Explain')}</Button>
                  )}
                </li>
              )
            })}
          </ul>
          {isOwner && graded.every((g) => g.is_correct) && !allAnswers && <p className="px-5 pb-2 text-sm text-muted">{t('You got every question right! 🎉')}</p>}
          {isOwner && graded.some((g) => g.is_correct) && (
            <div className="px-5 pb-4"><button type="button" className="min-h-9 text-sm font-semibold text-brand-700 hover:underline dark:text-brand-300" onClick={() => setAllAnswers(!allAnswers)}>{allAnswers ? t('Show only the ones to fix') : t('Show all {n} answers', { n: graded.length })}</button></div>
          )}
        </Card>
      )}
    </div>
  )
}

/** The evidence behind one concept's result: the questions it rests on, what earlier gap it links to, and (for staff) what to check next. */
function ConceptEvidence({ d, items, open, onToggle, isStaff }: { d: Diagnosis; items: GradedItem[]; open: boolean; onToggle: () => void; isStaff: boolean }) {
  const { t } = useT()
  const linked = d.linked_prerequisites ?? []
  const candidates = isStaff ? d.candidate_misconceptions ?? [] : []
  const stripTag = (p: string) => p.replace(/^\[[^\]]+\]\s*/, '')
  const right = items.filter((g) => g.is_correct).length
  if (!items.length && !linked.length && !candidates.length) return null
  return (
    <div className="mt-3 border-t border-line pt-3">
      {linked.length > 0 && (
        <p className="mb-2 flex items-start gap-1.5 text-xs text-muted">
          <GitBranch className="mt-0.5 size-3.5 shrink-0" />
          <span>{t('Builds on {list}.', { list: linked.map((p) => t('{name} ({status} in {source})', { name: p.concept_name, status: p.status === 'weak' ? t('not mastered') : t('partially understood'), source: p.source })).join('; ') })}</span>
        </p>
      )}
      <button type="button" onClick={onToggle} aria-expanded={open} className="flex min-h-8 w-full items-center justify-between gap-2 text-left text-xs font-semibold text-brand-700 dark:text-brand-300">
        <span>{t(items.length === 1 ? 'Evidence: {right} of {n} question right' : 'Evidence: {right} of {n} questions right', { right, n: items.length })}{d.status === 'insufficient_evidence' ? ` — ${t('not enough to judge yet')}` : ''}</span>
        <ChevronDown className={clsx('size-4 shrink-0 transition', open && 'rotate-180')} />
      </button>
      {open && (
        <div className="mt-2 space-y-2 animate-fade-in">
          {items.map((g) => (
            <div key={g.question_id} className="flex gap-2 rounded-lg bg-surface-2 p-2.5 text-xs">
              {g.is_correct ? <CheckCircle2 className="mt-0.5 size-4 shrink-0 text-[var(--status-good)]" aria-label={t('Correct')} /> : <XCircle className="mt-0.5 size-4 shrink-0 text-[var(--status-critical)]" aria-label={t('Incorrect')} />}
              <div className="min-w-0">
                <p>{g.prompt ? stripTag(g.prompt) : g.question_id}{(g.unsure || g.hint_used) && <span className="ml-2 inline-flex gap-1 align-middle">{g.unsure && <Pill tone="warning">{t('Not sure')}</Pill>}{g.hint_used && <Pill tone="info">{t('Used a hint')}</Pill>}</span>}</p>
                <p className="mt-1 text-muted">
                  {t('Chose')}: {g.selected_text ?? '—'}
                  {g.first_selected_text && <> ({t('first choice')}: {g.first_selected_text})</>}
                  {!g.is_correct && g.correct_text && <> · {t('Correct')}: {g.correct_text}</>}
                  {g.time_spent_seconds != null && <> · {t('{s}s', { s: g.time_spent_seconds })}</>}
                </p>
                {!g.is_correct && g.rationale && <p className="mt-0.5 text-muted">{g.rationale}</p>}
              </div>
            </div>
          ))}
          {d.error_patterns.length > 0 && <p className="text-xs text-muted">{t(d.error_patterns.length === 1 ? 'Error pattern' : 'Error patterns')}: {d.error_patterns
.map((e) => ERROR_LABELS[e] ?? humanize(e)).join(', ')}</p>}
          {candidates.map((m) => (
            <div key={m.id} className="rounded-lg border border-line p-2.5 text-xs">
              <p className="flex items-start gap-1.5 font-medium"><CircleAlert className="mt-0.5 size-3.5 shrink-0 text-[var(--status-serious)]" /> Possible misconception to check: {m.name}</p>
              {m.evidence && <p className="mt-1 text-muted">Look for: {m.evidence}</p>}
              {m.follow_up && <p className="mt-1 text-muted">Follow-up: {m.follow_up}</p>}
              <p className="mt-1 text-muted">A candidate only — confirm with the student before treating it as a misconception.</p>
            </div>
          ))}
          {isStaff && d.mastery_rule && <p className="text-xs text-muted"><span className="font-medium">Mastery rule:</span> {d.mastery_rule}</p>}
        </div>
      )}
    </div>
  )
}
