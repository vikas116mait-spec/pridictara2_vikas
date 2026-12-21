import clsx from 'clsx'
import { Crosshair, Eye, Home, ListOrdered, MessageCircleQuestion, Sparkles, Star, Timer, Wand2 } from 'lucide-react'
import { useEffect, useState } from 'react'
import { QuestionTimeline, TopicCompare, type TimelineItem } from './charts'
import { Alert, Button, Card, CardHeader, MasteryBadge, Pill, ProgressBar } from './ui'
import { ApiError, post } from '../lib/api'
import { ERROR_LABELS, humanize, pct } from '../lib/format'
import { useT } from '../lib/i18n'
import type { Diagnosis, FocusPlan, Report } from '../lib/types'

const MAX_FOCUS = 3

/** A first classroom move for each kind of mistake, used until (or without) the AI plan. */
const MOVES: Record<string, string> = {
  CALCULATION_ARITHMETIC: 'Ask for the working on paper and a quick estimate before the answer, then compare the two.',
  FORMULA_CONFUSION: 'Put two similar rules side by side and ask when each one is used, with one example each.',
  PREREQUISITE_CONCEPT_GAP: 'Spend 5 to 10 minutes on the building block first, then come back to this topic.',
  MISCONCEPTION_REPRESENTATION: 'Show an example where the wrong idea gives a wrong result, and let the student explain why.',
  CONCEPTUAL_MISCONCEPTION: 'Show an example where the wrong idea gives a wrong result, and let the student explain why.',
  IMPULSIVE_GUESS: 'Ask the student to say the reason out loud before choosing an answer.',
}
const DEFAULT_MOVE = 'Work through one example together, then give a similar one to try alone.'

/** Ranks the topics a teacher should take first: blocking gaps and gaps left open after practice, then the lowest scores. */
function focusOrder(matrix: Diagnosis[]): Diagnosis[] {
  const weight = { weak: 3, developing: 2, insufficient_evidence: 1, mastered: 0 } as const
  return matrix
    .filter((d) => d.status !== 'mastered')
    .map((d) => ({ d, w: weight[d.status] + (d.prerequisite_gap ? 2 : 0) + (d.persistent_gap ? 2 : 0) }))
    .sort((a, b) => b.w - a.w || a.d.score - b.d.score)
    .map((x) => x.d)
}

export function TeacherFocus({ report: r, isStaff }: { report: Report; isStaff: boolean }) {
  const { t } = useT()
  const graded = r.graded_items ?? []
  const ev = r.evidence_summary ?? {}
  const cmp = r.class_comparison?.enough ? r.class_comparison : null
  const p = r.cognitive_profile
  const [plan, setPlan] = useState<FocusPlan | null>(null)
  const [planBusy, setPlanBusy] = useState(false)
  const [planNote, setPlanNote] = useState<string | null>(null)
  const canPlan = isStaff || !r.awaiting_review

  // A plan made earlier is shown straight away; a new one is only written when someone asks for it.
  useEffect(() => {
    if (!canPlan) return
    let live = true
    post<{ plan: FocusPlan | null }>(`/report/${r.id}/focus-plan?cached_only=true`, {})
      .then((res) => { if (live && res.plan) setPlan(res.plan) })
      .catch(() => {})
    return () => { live = false }
  }, [r.id, canPlan])

  async function makePlan() {
    setPlanBusy(true)
    setPlanNote(null)
    try {
      const res = await post<{ plan: FocusPlan | null; detail?: string }>(`/report/${r.id}/focus-plan`, {})
      if (res.plan) setPlan(res.plan)
      else setPlanNote(res.detail ?? t('The AI could not write a plan just now. The focus list on this page still applies.'))
    } catch (e) {
      setPlanNote(e instanceof ApiError ? e.message : t('The AI could not write a plan just now. The focus list on this page still applies.'))
    } finally {
      setPlanBusy(false)
    }
  }

  const byId = Object.fromEntries(r.diagnoses_matrix.map((d) => [d.concept_id, d]))
  const ordered = focusOrder(r.diagnoses_matrix)
  const aiExtra = (plan?.focus ?? []).map((f) => byId[f.concept_id]).filter((d) => d && !ordered.slice(0, MAX_FOCUS).includes(d))
  const focus = [...ordered.slice(0, MAX_FOCUS), ...aiExtra].slice(0, MAX_FOCUS + 1)
  const aiFor = Object.fromEntries((plan?.focus ?? []).map((f) => [f.concept_id, f]))
  const minutes = Object.fromEntries(r.prescription.map((x) => [x.concept_id, x.recommended_duration_mins]))
  const mastered = r.diagnoses_matrix.filter((d) => d.status === 'mastered').length
  const timeline: TimelineItem[] = graded.map((g, i) => ({
    n: i + 1,
    topic: g.concept_name ?? byId[g.concept_id]?.concept_name ?? humanize(g.concept_id),
    seconds: g.time_spent_seconds ?? null,
    expected: g.benchmark_seconds ?? null,
    result: g.unsure ? 'unsure' : g.is_correct ? 'right' : 'wrong',
    hint: g.hint_used,
  }))
  const pace = p?.pace
  const firstTry = ev.first_attempt_accuracy

  return (
    <div className="flex flex-col gap-6">
      <Card>
        <CardHeader icon={Crosshair} title={t('Where to focus')} subtitle={t('The topics to work on first, with the evidence behind each')} />
        <div className="space-y-5 p-5 pt-4">
          <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
            <Stat value={pct(ev.accuracy ?? 0)} label={t('Score')} sub={cmp?.average != null ? t('Class average {v}', { v: pct(cmp.average) }) : t('{right} of {total} right', { right: ev.correct_answers ?? 0, total: ev.total_questions ?? 0 })} />
            <Stat value={`${mastered}/${r.diagnoses_matrix.length}`} label={t('Topics mastered')} sub={t('{n} to work on', { n: ordered.length })} />
            <Stat value={firstTry != null ? pct(firstTry) : '—'} label={t('Right first time')} sub={(ev.changed_to_incorrect ?? 0) > 0 ? t('{n} changed away from the right answer', { n: ev.changed_to_incorrect ?? 0 }) : t('Before any change of mind')} />
            {cmp?.above_share != null
              ? <Stat value={`${cmp.above_share}%`} label={t('Of the class scored lower')} sub={t('Compared with {n} classmates', { n: cmp.peers })} />
              : <Stat value={pace?.avg_seconds != null ? `${pace.avg_seconds}s` : '—'} label={t('Time per question')} sub={pace?.expected_seconds != null ? t('about {s}s expected', { s: pace.expected_seconds }) : ''} />}
          </div>

          {focus.length === 0 ? (
            <Alert tone="success">{t('Every topic in this test is mastered. Ready for the next chapter or harder questions.')}</Alert>
          ) : (
            <ol className="space-y-3">
              {focus.map((d, i) => {
                const wrong = graded.filter((g) => g.concept_id === d.concept_id && !g.is_correct)
                const reveals = [...new Set(wrong.map((g) => g.rationale).filter(Boolean) as string[])].slice(0, 2)
                const ai = aiFor[d.concept_id]
                const topError = d.error_patterns[0]
                const avg = cmp?.concepts?.[d.concept_id]
                return (
                  <li key={d.concept_id} className="rounded-2xl border border-black/[0.06] p-4 dark:border-white/10">
                    <div className="flex flex-wrap items-start gap-3">
                      <span className={clsx('grid size-8 shrink-0 place-items-center rounded-full text-sm font-bold text-white', i === 0 ? 'bg-gradient-to-br from-rose-500 to-orange-500' : 'bg-brand-500')}>{i + 1}</span>
                      <div className="min-w-0 flex-1">
                        <p className="font-semibold">{d.concept_name}</p>
                        <div className="mt-1 flex flex-wrap gap-1.5">
                          <MasteryBadge status={d.status} />
                          {d.prerequisite_gap && <Pill>{t('Blocks later topics')}</Pill>}
                          {d.persistent_gap && <Pill>{t('Still open after practice')}</Pill>}
                          {topError && <Pill>{t(ERROR_LABELS[topError] ?? humanize(topError))}</Pill>}
                        </div>
                      </div>
                      <div className="w-40 shrink-0 text-right">
                        <p className="text-xl font-bold tabular">{pct(d.score)}</p>
                        <ProgressBar value={d.score} className="mt-1" label={t('{name} mastery', { name: d.concept_name })} />
                        {avg != null && <p className="mt-1 text-xs text-[var(--text-secondary)]">{t('Class average {v}', { v: pct(avg) })}</p>}
                      </div>
                    </div>
                    <div className="mt-3 grid gap-3 text-sm md:grid-cols-2">
                      <div>
                        <p className="text-xs font-semibold uppercase tracking-wider text-[var(--text-secondary)]">{t('What the answers show')}</p>
                        <p className="mt-1">{ai?.why || d.reason}</p>
                        {reveals.length > 0 && <ul className="mt-1 list-disc space-y-0.5 pl-5 text-[var(--text-secondary)]">{reveals.map((x) => <li key={x}>{x}</li>)}</ul>}
                        {isStaff && (d.candidate_misconceptions ?? []).slice(0, 1).map((m) => <p key={m.id} className="mt-1 text-xs text-[var(--text-secondary)]">{t('Possible misconception to check:')} {m.name}</p>)}
                      </div>
                      {isStaff && (
                        <div>
                          <p className="flex items-center gap-1 text-xs font-semibold uppercase tracking-wider text-[var(--text-secondary)]">{t('What to do next')}{ai?.teach && <Sparkles className="size-3 text-violet-500" aria-label={t('Written by AI')} />}</p>
                          <p className="mt-1">{ai?.teach || t(MOVES[topError ?? ''] ?? DEFAULT_MOVE)}</p>
                          {ai?.check_question && <p className="mt-1 text-[var(--text-secondary)]"><strong className="text-[var(--text-primary)]">{t('Check with:')}</strong> {ai.check_question}</p>}
                          <p className="mt-1 flex items-center gap-1 text-xs text-[var(--text-secondary)]"><Timer className="size-3" /> {t('{n} min', { n: ai?.minutes ?? minutes[d.concept_id] ?? 10 })}</p>
                        </div>
                      )}
                    </div>
                  </li>
                )
              })}
            </ol>
          )}

          {canPlan && (
            <div className="rounded-2xl bg-gradient-to-br from-violet-50 to-sky-50 p-4 dark:from-violet-500/10 dark:to-sky-500/10">
              {plan ? (
                <div className="space-y-3 text-sm">
                  <p className="flex items-center gap-2 font-semibold"><Wand2 className="size-4 text-violet-600" /> {isStaff ? t('Teaching plan (written by AI from this report)') : t('Summary (written by AI from this report)')}</p>
                  <p>{plan.summary}</p>
                  {plan.strength && <p className="flex gap-2"><Star className="mt-0.5 size-4 shrink-0 text-amber-500" /> {plan.strength}</p>}
                  {plan.watch_for && <p className="flex gap-2"><Eye className="mt-0.5 size-4 shrink-0 text-[var(--status-serious)]" /> {plan.watch_for}</p>}
                  {plan.ask_student && plan.ask_student.length > 0 && (
                    <div>
                      <p className="flex items-center gap-2 font-medium"><MessageCircleQuestion className="size-4" /> {t('Ask the student')}</p>
                      <ul className="mt-1 list-disc space-y-0.5 pl-6">{plan.ask_student.map((q) => <li key={q}>{q}</li>)}</ul>
                    </div>
                  )}
                  {plan.home_tip && <p className="flex gap-2"><Home className="mt-0.5 size-4 shrink-0 text-emerald-600" /> <span><strong>{t('At home:')}</strong> {plan.home_tip}</span></p>}
                  <p className="text-xs text-[var(--text-secondary)]">{t('AI can make mistakes. Check the plan against the answers below.')}</p>
                </div>
              ) : (
                <div className="flex flex-wrap items-center gap-3">
                  <Wand2 className="size-5 text-violet-600" />
                  <p className="min-w-0 flex-1 text-sm">{isStaff ? t('Let the AI turn this evidence into a lesson plan: what to teach, a question to check it, and what to ask the student.') : t('Let the AI explain this result in plain words, with one thing to try at home.')}</p>
                  <Button size="sm" icon={Sparkles} loading={planBusy} onClick={makePlan} className="no-print">{isStaff ? t('Make a teaching plan') : t('Explain this result')}</Button>
                  {planNote && <p className="w-full text-sm text-[var(--text-secondary)]">{planNote}</p>}
                </div>
              )}
            </div>
          )}
        </div>
      </Card>

      <div className="grid gap-6 lg:grid-cols-2">
        <Card>
          <CardHeader icon={ListOrdered} title={t('Topic scores')} subtitle={cmp ? t('This student against the class average (dashed line: mastery)') : t('Dashed line: mastery')} />
          <div className="p-5 pt-3"><TopicCompare items={r.diagnoses_matrix.map((d) => ({ name: d.concept_name, score: d.score, classAverage: cmp?.concepts?.[d.concept_id] ?? null }))} /></div>
        </Card>
        {timeline.length > 0 && (
          <Card>
            <CardHeader icon={Timer} title={t('Question by question')} subtitle={timeline.every((x) => x.expected) ? t('Time taken against the expected time (1×), in the order answered') : t('Time taken, in the order answered')} />
            <div className="p-5 pt-3"><QuestionTimeline items={timeline} /></div>
          </Card>
        )}
      </div>
    </div>
  )
}

function Stat({ value, label, sub }: { value: string; label: string; sub?: string }) {
  return (
    <div className="rounded-xl bg-black/[0.03] p-3 dark:bg-white/[0.04]">
      <p className="text-2xl font-bold tabular">{value}</p>
      <p className="text-sm font-medium">{label}</p>
      {sub && <p className="text-xs text-[var(--text-secondary)]">{sub}</p>}
    </div>
  )
}
