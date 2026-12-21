import clsx from 'clsx'
import { BookOpenCheck, Camera, Printer, CheckCircle2, ChevronDown, CircleAlert, Clock, FileText, GitBranch, Hourglass, ListChecks, MessageSquareText, PartyPopper, Route, Sparkles, Star, TrendingUp, XCircle } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import { Link, useLocation, useNavigate, useParams } from 'react-router-dom'
import { ImpactBars, ScoreRing } from '../components/charts'
import { CognitiveProfile } from '../components/CognitiveProfile'
import { Findings, TeacherFocus } from '../components/TeacherFocus'
import { ReportFollowups } from '../components/Followups'
import { useTutor } from '../components/Tutor'
import { ConfettiLayer } from '../components/fun'
import { resultHeadline, useConfetti } from '../lib/fun'
import { Alert, Button, Card, CardHeader, ErrorState, Markdown, MasteryBadge, PageHeader, Pill, ProgressBar, RiskBadge, Spinner, Textarea } from '../components/ui'
import { ApiError, post } from '../lib/api'
import { useAuth } from '../lib/auth'
import { dateTime, ERROR_LABELS, humanize, pct } from '../lib/format'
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

  // Right after a student submits: a burst of confetti for a strong result or a measured improvement.
  useEffect(() => {
    if (!r || celebrated.current || !state?.result || user!.id !== r.student_id) return
    celebrated.current = true
    const improved = r.learning_impact.some((i) => !i.is_projected && i.mastery_after > i.mastery_before)
    if ((r.evidence_summary?.accuracy ?? 0) >= 0.7 || improved) burst(130)
  }, [r, state, user, burst])

  if (loading && !r) return <Spinner label={t('Loading report…')} />
  if (error) return <ErrorState error={error} onRetry={reload} />
  if (!r) return null

  const isStaff = user!.role === 'TEACHER' || user!.role === 'ADMIN'
  const ev = r.evidence_summary ?? {}
  const tabs = REPORT_TABS.filter((tb) => r[tb.key])
  const activeTab = tab ?? tabs[0]?.key
  const errors = Object.entries(ev.error_distribution ?? {}).sort((a, b) => b[1] - a[1])
  const measured = r.learning_impact.some((i) => !i.is_projected)
  // Saved with the report, so the review is still here after a reload or when opened later.
  const graded = r.graded_items?.length ? r.graded_items : state?.result?.graded_items ?? []
  const isOwner = user!.id === r.student_id
  const stripTag = (p: string) => p.replace(/^\[[^\]]+\]\s*/, '')
  const headline = resultHeadline(ev.accuracy ?? 0)
  const strengths = r.diagnoses_matrix.filter((d) => d.status === 'mastered')
  const improvedConcepts = r.learning_impact.filter((i) => !i.is_projected && i.mastery_after > i.mastery_before)

  async function retake() {
    if (!r?.retake) return
    setRetaking(true)
    try {
      const view = await post<{ session_id: string }>('/diagnostic/adaptive/start', { ...r.retake, reassessment: true })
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
        action={<div className="flex flex-wrap items-center gap-2"><Button size="sm" variant="secondary" icon={Printer} className="no-print" onClick={() => { setPrinting(true); setAllAnswers(true); setTimeout(() => window.print(), 50) }}>{t('Print / Save as PDF')}</Button>{!isOwner && <RiskBadge level={r.risk_prediction?.overall_risk_level} />}
          {r.moderator_status === 'PENDING_REVIEW' ? <Pill><Hourglass className="mr-1 size-3" /> {t('Awaiting teacher review')}</Pill>
            : r.moderator_status === 'APPROVED' ? <Pill><CheckCircle2 className="mr-1 size-3 text-[var(--status-good)]" /> {t('Reviewed by teacher')}</Pill> : null}</div>}
      />

      <ConfettiLayer pieces={confettiPieces} />

      {isOwner && improvedConcepts.length > 0 && (
        <div className="flex animate-pop items-center gap-4 rounded-2xl bg-gradient-to-r from-emerald-500 to-teal-600 p-5 text-white shadow-lg shadow-emerald-600/20">
          <PartyPopper className="size-8 shrink-0" />
          <div>
            <p className="text-lg font-bold">{t(improvedConcepts.length === 1 ? 'You improved in {n} topic since last time!' : 'You improved in {n} topics since last time!', { n: improvedConcepts.length })}</p>
            <p className="text-sm text-white/90">{improvedConcepts.slice(0, 4).map((i) => `${i.concept_name} +${Math.round((i.mastery_after - i.mastery_before) * 100)}`).join(' · ')}</p>
          </div>
        </div>
      )}

      {/* Score hero */}
      <Card className="grid items-center gap-6 p-6 md:grid-cols-[auto_1fr]">
        <ScoreRing value={ev.accuracy ?? 0} label={isOwner ? t('score') : t('accuracy')} />
        {isOwner ? (
          <div className="space-y-2">
            <p className="text-2xl font-bold tabular">{t('{right} of {total} right', { right: ev.correct_answers ?? 0, total: ev.total_questions ?? 0 })}</p>
            <p className="text-sm text-[var(--text-secondary)]">{r.prescription.length > 0 ? t(r.prescription.length === 1 ? 'Your path below shows the {n} topic to practise next, in order.' : 'Your path below shows the {n} topics to practise next, in order.', { n: r.prescription.length }) : t('You know everything in this skill check. Try a new chapter!')}</p>
            {(ev.changed_to_correct ?? 0) > 0 && <p className="text-sm text-[var(--text-secondary)]">{t(ev.changed_to_correct === 1 ? 'You fixed {n} answer by checking your work. Nice!' : 'You fixed {n} answers by checking your work. Nice!', { n: ev.changed_to_correct ?? 0 })}</p>}
          </div>
        ) : (
        <div className="space-y-4">
          <div className="grid grid-cols-3 gap-4">
            <div><p className="text-2xl font-bold tabular">{ev.correct_answers ?? 0}/{ev.total_questions ?? 0}</p><p className="text-xs text-[var(--text-secondary)]">{t('correct')}</p></div>
            <div><p className="text-2xl font-bold tabular">{ev.avg_time_per_question ?? 0}s</p><p className="text-xs text-[var(--text-secondary)]">{t('avg per question')}</p></div>
            <div><p className="text-2xl font-bold tabular">{ev.total_answer_revisions ?? 0}</p><p className="text-xs text-[var(--text-secondary)]">{t('answer changes')}</p></div>
          </div>
          {ev.first_attempt_accuracy != null && (
            <p className="text-sm text-[var(--text-secondary)]">
              {t('First attempts:')} <strong className="text-[var(--text-primary)]">{ev.first_attempt_correct ?? 0}/{ev.total_questions ?? 0}</strong> {t('right the first time')}
              {(ev.changed_to_correct ?? 0) > 0 && <> · {t('{n} corrected after a change of mind', { n: ev.changed_to_correct ?? 0 })}</>}
              {(ev.changed_to_incorrect ?? 0) > 0 && <> · {t('{n} changed away from the right answer', { n: ev.changed_to_incorrect ?? 0 })}</>}
            </p>
          )}
          {errors.length > 0 && (
            <div>
              <p className="mb-2 text-xs font-semibold uppercase tracking-wider text-[var(--text-secondary)]">{t('Mistake patterns')}</p>
              <div className="flex flex-wrap gap-2">
                {errors.map(([k, v]) => <Pill key={k}>{ERROR_LABELS[k] ?? humanize(k)} × {v}</Pill>)}
              </div>
            </div>
          )}
          {r.risk_prediction?.longitudinal_trajectory_note && <p className="text-sm text-[var(--text-secondary)]">{r.risk_prediction.longitudinal_trajectory_note}</p>}
        </div>
        )}
      </Card>

      {!isOwner && <TeacherFocus report={r} isStaff={isStaff} onChanged={reload} />}

      {!isOwner && (r.followups?.length ?? 0) > 0 && <ReportFollowups items={r.followups!} />}

      {r.learning_difficulty_note && (
        <Card className="flex gap-3 p-5">
          <MessageSquareText className="mt-0.5 size-5 shrink-0 text-brand-600 dark:text-brand-300" />
          <div>
            <p className="text-sm font-semibold">{isOwner ? t('What you told us you find tricky') : t('What the student says they find tricky')}</p>
            <p className="mt-1 whitespace-pre-wrap text-sm text-[var(--text-secondary)]">{r.learning_difficulty_note}</p>
          </div>
        </Card>
      )}

      {isOwner && !r.awaiting_review && <Findings items={ev.key_findings ?? []} forStudent />}

      {isOwner && strengths.length > 0 && (
        <Card className="flex flex-wrap items-center gap-3 border-amber-400/30 bg-gradient-to-r from-amber-50 to-transparent p-5 dark:from-amber-500/10">
          <span className="grid size-10 shrink-0 place-items-center rounded-xl bg-gradient-to-br from-amber-400 to-orange-500 text-white"><Star className="size-5" /></span>
          <div className="min-w-0 flex-1">
            <p className="font-semibold">{t('What you’ve nailed')}</p>
            <div className="mt-1.5 flex flex-wrap gap-1.5">{strengths.map((d) => <span key={d.concept_id} className="rounded-full bg-white px-2.5 py-0.5 text-xs font-medium shadow-sm dark:bg-white/10">⭐ {d.concept_name}</span>)}</div>
          </div>
        </Card>
      )}

      {r.cognitive_profile && <CognitiveProfile profile={r.cognitive_profile} isOwner={isOwner} />}

      {/* Diagnosis per concept */}
      <details className={clsx('group', isOwner && 'order-1')} open={printing || !isOwner || undefined}>
        <summary className={clsx('mb-3 flex list-none items-center justify-between gap-3 text-lg font-semibold [&::-webkit-details-marker]:hidden', isOwner && 'cursor-pointer rounded-2xl border border-black/[0.06] bg-[var(--surface-1)] px-5 py-4 dark:border-white/10')}>
          {isOwner ? t('See topic by topic') : t('Concept by concept')}
          {isOwner && <ChevronDown className="size-4 transition group-open:rotate-180" />}
        </summary>
        <div className="grid gap-4 md:grid-cols-2">
          {r.diagnoses_matrix.map((d) => (
            <Card key={d.concept_id} className="avoid-break p-5 animate-fade-up">
              <div className="flex items-start justify-between gap-3">
                <div>
                  <p className="font-semibold">{d.concept_name}</p>
                  <div className="mt-1.5 flex flex-wrap gap-1.5"><MasteryBadge status={d.status} />{d.prerequisite_gap && <Pill>{isOwner ? t('Needed for later topics') : t('Blocks later topics')}</Pill>}{d.persistent_gap && <Pill>{t('Still open after practice')}</Pill>}</div>
                </div>
                <div className="shrink-0 text-right">
                  <p className="text-2xl font-bold tabular">{t('{right} of {n} right', { right: Math.round(d.accuracy * d.supporting_question_ids.length), n: d.supporting_question_ids.length })}</p>
                  <p className="text-xs text-[var(--text-secondary)]">{t('Mastery estimate {v}', { v: pct(d.score) })}</p>
                </div>
              </div>
              <ProgressBar value={d.accuracy} className="mt-3" label={t('{name}: answers right', { name: d.concept_name })} />
              <p className="mt-3 text-sm text-[var(--text-secondary)]">{d.reason}</p>
              <div className="mt-3 flex items-center gap-3 text-xs text-[var(--text-secondary)]">
                <span className="flex items-center gap-1"><Clock className="size-3" /> {t('{s}s avg', { s: d.avg_time_seconds })}</span>
                <span>{t('{n}% correct', { n: Math.round(d.accuracy * 100) })}</span>
                {d.first_attempt_accuracy != null && d.first_attempt_accuracy !== d.accuracy && <span>{t('{n}% first try', { n: Math.round(d.first_attempt_accuracy * 100) })}</span>}
                <button className="ml-auto flex items-center gap-1 font-medium text-brand-600 hover:underline dark:text-brand-300" onClick={() => tutor.open({ concept_id: d.concept_id, concept_name: d.concept_name, starter: t('Help me understand {name}', { name: d.concept_name }) })}>
                  <Sparkles className="size-3" /> {t('Ask tutor')}
                </button>
              </div>
              <ConceptEvidence d={d} items={graded.filter((g) => g.concept_id === d.concept_id)} open={printing || openEvidence === d.concept_id} onToggle={() => setOpenEvidence(openEvidence === d.concept_id ? null : d.concept_id)} isStaff={isStaff} />
            </Card>
          ))}
        </div>
      </details>

      <div className={clsx('grid gap-6', !isOwner && measured && 'lg:grid-cols-2')}>
        {/* Recovery path */}
        <Card>
          <CardHeader icon={Route} title={isOwner ? t('Your path forward') : t('Recovery path')} subtitle={isOwner ? t('Step by step: foundations first, then the topics they unlock') : t('Foundations first, then the topics they unlock')} />
          <ol className="relative space-y-4 p-5 pt-4">
            {r.prescription.length === 0 && <p className="text-sm text-[var(--text-secondary)]">{t('Nothing to fix — everything is mastered. 🎉')}</p>}
            {isOwner && r.retake && r.prescription.length > 0 && (
              <li className="order-last flex items-center justify-between gap-3 rounded-xl bg-black/[0.03] p-3 text-sm dark:bg-white/[0.04]">
                <span className="text-[var(--text-secondary)]">{t("Finished practising? Take this skill check again to see how much you've improved.")}</span>
                <Button size="sm" icon={TrendingUp} loading={retaking} onClick={retake}>{t('Retake')}</Button>
              </li>
            )}
            {r.prescription.map((p, i) => (
              <li key={p.concept_id} className="relative flex gap-4">
                {i < r.prescription.length - 1 && <span className="absolute left-4 top-9 h-[calc(100%-12px)] w-px bg-black/10 dark:bg-white/10" />}
                <span className={clsx('z-10 grid size-8 shrink-0 place-items-center rounded-full text-sm font-semibold text-white', p.is_prerequisite_gap ? 'bg-gradient-to-br from-brand-600 to-violet-600' : 'bg-brand-400')}>{p.step_number}</span>
                <div className="flex-1">
                  <p className="font-medium">{p.concept_name}{p.is_additional && <Pill className="ml-2">{t('Extra support')}</Pill>}</p>
                  <p className="text-sm text-[var(--text-secondary)]">{isOwner ? (p.is_prerequisite_gap ? t('Building block') : t('Practice')) : p.is_prerequisite_gap ? t('Prerequisite foundation') : t('Core practice')} · {t('{n} min', { n: p.recommended_duration_mins })}</p>
                  {p.reason && <p className="mt-0.5 text-xs text-[var(--text-secondary)]">{p.reason}</p>}
                </div>
                {user!.id === r.student_id && <Link to={`/practice?concept=${encodeURIComponent(p.concept_id)}`}><Button size="sm" variant="secondary" icon={BookOpenCheck}>{t('Practice')}</Button></Link>}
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
            <p className="text-sm text-[var(--text-secondary)]">{t('No written report.')}</p>
          ) : (
            <>
              <div className="mb-4 flex flex-wrap gap-1 border-b border-black/5 dark:border-white/10" role="tablist">
                {tabs.map((tb) => (
                  <button key={tb.key} role="tab" aria-selected={activeTab === tb.key} onClick={() => setTab(tb.key)}
                    className={clsx('-mb-px border-b-2 px-3 py-2 text-sm', activeTab === tb.key ? 'border-brand-500 font-medium' : 'border-transparent text-[var(--text-secondary)]')}>
                    {t(tb.label)}
                  </button>
                ))}
              </div>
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
              <li key={rw.question_id} className="rounded-xl bg-black/[0.03] p-3 text-sm dark:bg-white/[0.04]">
                <p className="font-mono text-xs text-[var(--text-secondary)]">{rw.question_id}</p>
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
          <div className="flex justify-end"><Button icon={CheckCircle2} loading={approving} onClick={approve}>Approve &amp; send to student</Button></div>
        </Card>
      )}

      {/* Answer review (right after submitting) */}
      {graded.length > 0 && (
        <Card>
          <CardHeader icon={ListChecks} title={isOwner ? t('Check your answers') : t('Answer review')} subtitle={isOwner ? (allAnswers ? t('Tap Explain on any you got wrong') : t('The ones to fix. Tap Explain to see why.')) : t('What the student chose and why')} />
          <ul className="divide-y divide-black/5 p-2 dark:divide-white/5">
            {graded.map((g, i) => ({ g, i })).filter(({ g }) => !isOwner || allAnswers || !g.is_correct).map(({ g, i }) => {
              const conceptName = g.concept_name ?? r.diagnoses_matrix.find((d) => d.concept_id === g.concept_id)?.concept_name ?? humanize(g.concept_id)
              return (
                <li key={g.question_id} className="flex gap-3 px-3 py-3">
                  {g.is_correct ? <CheckCircle2 className="mt-0.5 size-5 shrink-0 text-[var(--status-good)]" aria-label={t('Correct')} /> : <XCircle className="mt-0.5 size-5 shrink-0 text-[var(--status-critical)]" aria-label={t('Incorrect')} />}
                  <div className="min-w-0 flex-1 text-sm">
                    <p className="font-medium">{i + 1}. {g.prompt ? stripTag(g.prompt) : conceptName}{(g.unsure || g.hint_used) && <span className="ml-2 inline-flex gap-1 align-middle">{g.unsure && <Pill className="bg-amber-100 text-amber-800 dark:bg-amber-500/15 dark:text-amber-300">{t('Not sure')}</Pill>}{g.hint_used && <Pill className="bg-sky-100 text-sky-800 dark:bg-sky-500/15 dark:text-sky-300">{t('Used a hint')}</Pill>}</span>}</p>
                    {g.selected_text && <p className="mt-1 text-[var(--text-secondary)]">{isOwner ? t('Your answer') : t('Answer')}: {g.selected_text}{!g.is_correct && g.correct_text && <> · {t('Correct')}: <span className="text-[var(--text-primary)]">{g.correct_text}</span></>}</p>}
                    {g.first_selected_text && <p className="mt-1 text-xs text-[var(--text-secondary)]">{t('First choice')}: {g.first_selected_text}</p>}
                    {!g.is_correct && g.rationale && <p className="mt-1 text-xs text-[var(--text-secondary)]">{g.rationale}</p>}
                  </div>
                  {!g.is_correct && isOwner && (
                    <Button size="sm" variant="ghost" icon={Sparkles} onClick={() => tutor.open({ question_id: g.question_id, concept_id: g.concept_id, question_title: conceptName, selected_option_id: g.selected_option_id, report_id: r.id, starter: t('Why was my answer wrong?') })}>{t('Explain')}</Button>
                  )}
                </li>
              )
            })}
          </ul>
          {isOwner && graded.every((g) => g.is_correct) && !allAnswers && <p className="px-5 pb-2 text-sm text-[var(--text-secondary)]">{t('You got every question right! 🎉')}</p>}
          {isOwner && graded.some((g) => g.is_correct) && (
            <div className="px-5 pb-4"><button className="text-sm font-medium text-brand-600 hover:underline dark:text-brand-300" onClick={() => setAllAnswers(!allAnswers)}>{allAnswers ? t('Show only the ones to fix') : t('Show all {n} answers', { n: graded.length })}</button></div>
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
    <div className="mt-3 border-t border-black/5 pt-3 dark:border-white/10">
      {linked.length > 0 && (
        <p className="mb-2 flex items-start gap-1.5 text-xs text-[var(--text-secondary)]">
          <GitBranch className="mt-0.5 size-3.5 shrink-0" />
          <span>{t('Builds on {list}.', { list: linked.map((p) => t('{name} ({status} in {source})', { name: p.concept_name, status: p.status === 'weak' ? t('not mastered') : t('partially understood'), source: p.source })).join('; ') })}</span>
        </p>
      )}
      <button onClick={onToggle} aria-expanded={open} className="flex w-full items-center justify-between text-left text-xs font-medium text-brand-600 dark:text-brand-300">
        <span>{t(items.length === 1 ? 'Evidence: {right} of {n} question right' : 'Evidence: {right} of {n} questions right', { right, n: items.length })}{d.status === 'insufficient_evidence' ? ` — ${t('not enough to judge yet')}` : ''}</span>
        <ChevronDown className={clsx('size-4 transition', open && 'rotate-180')} />
      </button>
      {open && (
        <div className="mt-2 space-y-2">
          {items.map((g) => (
            <div key={g.question_id} className="flex gap-2 rounded-lg bg-black/[0.03] p-2.5 text-xs dark:bg-white/[0.04]">
              {g.is_correct ? <CheckCircle2 className="mt-0.5 size-4 shrink-0 text-[var(--status-good)]" aria-label={t('Correct')} /> : <XCircle className="mt-0.5 size-4 shrink-0 text-[var(--status-critical)]" aria-label={t('Incorrect')} />}
              <div className="min-w-0">
                <p>{g.prompt ? stripTag(g.prompt) : g.question_id}{(g.unsure || g.hint_used) && <span className="ml-2 inline-flex gap-1 align-middle">{g.unsure && <Pill className="bg-amber-100 text-amber-800 dark:bg-amber-500/15 dark:text-amber-300">{t('Not sure')}</Pill>}{g.hint_used && <Pill className="bg-sky-100 text-sky-800 dark:bg-sky-500/15 dark:text-sky-300">{t('Used a hint')}</Pill>}</span>}</p>
                <p className="mt-1 text-[var(--text-secondary)]">
                  {t('Chose')}: {g.selected_text ?? '—'}
                  {g.first_selected_text && <> ({t('first choice')}: {g.first_selected_text})</>}
                  {!g.is_correct && g.correct_text && <> · {t('Correct')}: {g.correct_text}</>}
                  {g.time_spent_seconds != null && <> · {t('{s}s', { s: g.time_spent_seconds })}</>}
                </p>
                {!g.is_correct && g.rationale && <p className="mt-0.5 text-[var(--text-secondary)]">{g.rationale}</p>}
              </div>
            </div>
          ))}
          {d.error_patterns.length > 0 && <p className="text-xs text-[var(--text-secondary)]">{t(d.error_patterns.length === 1 ? 'Error pattern' : 'Error patterns')}: {d.error_patterns
.map((e) => ERROR_LABELS[e] ?? humanize(e)).join(', ')}</p>}
          {candidates.map((m) => (
            <div key={m.id} className="rounded-lg border border-black/[0.06] p-2.5 text-xs dark:border-white/10">
              <p className="flex items-start gap-1.5 font-medium"><CircleAlert className="mt-0.5 size-3.5 shrink-0 text-[var(--status-serious)]" /> Possible misconception to check: {m.name}</p>
              {m.evidence && <p className="mt-1 text-[var(--text-secondary)]">Look for: {m.evidence}</p>}
              {m.follow_up && <p className="mt-1 text-[var(--text-secondary)]">Follow-up: {m.follow_up}</p>}
              <p className="mt-1 text-[var(--text-secondary)]">A candidate only — confirm with the student before treating it as a misconception.</p>
            </div>
          ))}
          {isStaff && d.mastery_rule && <p className="text-xs text-[var(--text-secondary)]"><span className="font-medium">Mastery rule:</span> {d.mastery_rule}</p>}
        </div>
      )}
    </div>
  )
}
