import clsx from 'clsx'
import { ArrowRight, BookOpenCheck, CheckCircle2, ChevronDown, CircleAlert, ExternalLink, Flame, Hand, LifeBuoy, PlayCircle, Printer, Star, Trophy } from 'lucide-react'
import { useMemo, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import QuestionCard from '../components/QuestionCard'
import { ConfettiLayer } from '../components/fun'
import { cheerRight, cheerWrong, useConfetti } from '../lib/fun'
import { Alert, Button, Card, EmptyState, ErrorState, Modal, PageHeader, Pill, ProgressBar, Select, Spinner } from '../components/ui'
import { ApiError, post, qs } from '../lib/api'
import { useAuth } from '../lib/auth'
import { useApi } from '../lib/hooks'
import { useT } from '../lib/i18n'
import type { Dashboard, Module, PracticeResult, PublicQuestion } from '../lib/types'

export default function PracticePage() {
  const { user } = useAuth()
  const { t } = useT()
  const [params, setParams] = useSearchParams()
  const focus = params.get('concept')
  const dash = useApi<Dashboard>(`/student/dashboard/${user!.id}`)
  const conceptIds = useMemo(() => {
    // The recovery path of the latest report (prerequisites first), then any other open gap.
    const gaps = dash.data ? [...(dash.data.recommended_modules ?? []).map((m) => m.concept_id), ...dash.data.prerequisite_gaps, ...dash.data.weak_concepts] : []
    // Gaps keep their order; a topic opened from a report is added at the end, so the list never jumps around.
    const ids = Array.from(new Set([...gaps, ...(focus ? [focus] : [])]))
    return ids.join(',')
  }, [dash.data, focus])
  // No gaps and nothing picked means there is nothing to practise (not "every module there is").
  const catalog = useApi<{ modules: Module[] }>(dash.data && conceptIds ? `/modules/catalog${qs({ concept_ids: conceptIds })}` : null)
  const modules = catalog.data?.modules ?? []
  const active = modules.find((m) => m.concept_id === focus) ?? modules[0]
  // The next unfinished module after this one (wrapping round), for the "what next" button.
  const activeIdx = active ? modules.indexOf(active) : -1
  const next = [...modules.slice(activeIdx + 1), ...modules.slice(0, Math.max(activeIdx, 0))].find((m) => m.completion_status !== 'completed')
  const finished = modules.filter((m) => m.completion_status === 'completed').length

  if (dash.error) return <ErrorState error={dash.error} onRetry={dash.reload} />
  if ((dash.loading || catalog.loading) && !catalog.data) return <Spinner />
  if (catalog.error) return <ErrorState error={catalog.error} onRetry={catalog.reload} />

  return (
    <div>
      <PageHeader eyebrow={t('Practice')} title={t('My lessons')} subtitle={t("Learn, see an example, then try it yourself. You'll know straight away if you got it right.")}
        action={modules.length > 0 ? <div className="flex items-center gap-2 rounded-2xl border border-black/[0.06] bg-[var(--surface-1)] px-4 py-2 text-sm dark:border-white/10"><Trophy className="size-4 text-amber-500" /><span>{t('{done} of {total} lessons done', { done: finished, total: modules.length })}</span></div> : undefined} />
      {modules.length === 0 ? (
        <Card><EmptyState icon={BookOpenCheck} title={t('Nothing to practise yet')} action={<Link to="/diagnostic/new"><Button>{t('Take a skill check')}</Button></Link>}>{t('Take a skill check and your lessons will appear here.')}</EmptyState></Card>
      ) : (
        <div className="grid gap-6 lg:grid-cols-[280px_1fr]">
          <div className="lg:hidden">
            <Select label={t('Lesson {n} of {total}', { n: activeIdx + 1, total: modules.length })} value={active?.concept_id ?? ''} onChange={(e) => setParams({ concept: e.target.value })}>
              {modules.map((m, i) => <option key={m.module_id} value={m.concept_id}>{i + 1}. {m.concept_name}{m.completion_status === 'completed' ? ' ✓' : ''}</option>)}
            </Select>
          </div>
          <div className="hidden min-w-0 space-y-2 lg:block">
            {modules.map((m, i) => (
              <button key={m.module_id} onClick={() => setParams({ concept: m.concept_id })}
                className={clsx('w-full rounded-2xl border p-4 text-left transition', active?.module_id === m.module_id ? 'border-brand-500 bg-brand-50 shadow-sm dark:bg-brand-900/20' : 'border-black/[0.06] bg-[var(--surface-1)] hover:-translate-y-0.5 hover:border-black/15 hover:shadow-sm dark:border-white/10')}>
                <div className="flex items-start justify-between gap-2">
                  <p className="flex items-start gap-2 text-sm font-medium">
                    <span className={clsx('grid size-6 shrink-0 place-items-center rounded-full text-xs font-semibold', m.completion_status === 'completed' ? 'bg-emerald-500 text-white' : 'bg-black/[0.06] dark:bg-white/10')}>{m.completion_status === 'completed' ? <Star className="size-3" aria-hidden /> : i + 1}</span>
                    {m.concept_name}
                  </p>
                  {m.completion_status === 'completed' && <CheckCircle2 className="size-4 shrink-0 text-[var(--status-good)]" aria-label={t('Completed')} />}
                </div>
                <div className="mt-1.5 flex flex-wrap gap-1">
                  {m.is_additional ? <Pill>{t('Extra support')}</Pill> : m.is_prerequisite && <Pill>{t('Building block')}</Pill>}
                </div>
                <ProgressBar value={m.progress_percent / 100} className="mt-3 h-1.5" color={m.completion_status === 'completed' ? 'var(--status-good)' : undefined} label={t('{name} progress', { name: m.concept_name })} />
              </button>
            ))}
          </div>
          {active && <ModuleView key={active.module_id} module={active} next={next} onNext={next ? () => setParams({ concept: next.concept_id }) : undefined} onChanged={catalog.reload} />}
        </div>
      )}
    </div>
  )
}

function ModuleView({ module: m, next, onNext, onChanged }: { module: Module; next?: Module; onNext?: () => void; onChanged: () => void }) {
  const { t } = useT()
  const [tier, setTier] = useState(0)
  const [selected, setSelected] = useState<Record<string, string>>({})
  const [results, setResults] = useState<Record<string, PracticeResult>>({})
  const [openExample, setOpenExample] = useState<number | null>(0)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [worksheet, setWorksheet] = useState(false)
  const [streak, setStreak] = useState(0)
  const hasExamples = m.worked_examples.length > 0
  const steps = [
    { key: 'learn', label: t('Learn') },
    ...(hasExamples ? [{ key: 'examples', label: m.worked_examples.length === 1 ? t('Example') : t('Examples') }] : []),
    { key: 'practice', label: t('Practice') },
  ] as const
  // A lesson already started (or finished) opens on practice; a new one starts with the explanation.
  const [step, setStep] = useState(m.progress_percent > 0 ? steps.length - 1 : 0)
  const stepKey = steps[Math.min(step, steps.length - 1)].key
  const confetti = useConfetti()
  const q = m.practice_questions[tier]
  const done = Object.keys(results).length
  const correct = Object.values(results).filter((r) => r.is_correct).length

  async function check() {
    if (!q || !selected[q.id]) return
    setBusy(true)
    setError(null)
    try {
      const r = await post<PracticeResult>('/practice/attempt', { module_id: m.module_id, concept_id: m.concept_id, question_id: q.id, selected_option_id: selected[q.id] })
      const all = { ...results, [q.id]: r }
      setResults(all)
      setStreak((s) => (r.is_correct ? s + 1 : 0))
      const n = Object.keys(all).length
      if (n >= m.practice_questions.length) confetti.burst(140)
      else if (r.is_correct) confetti.burst(60)
      // A module that is already complete stays complete; practising it again only adds practice history.
      if (m.completion_status !== 'completed') {
        await post('/modules/complete', {
          module_id: m.module_id, concept_id: m.concept_id,
          status: n >= m.practice_questions.length ? 'completed' : 'in_progress',
          progress_percent: Math.max(m.progress_percent, Math.round((n / m.practice_questions.length) * 100)),
        })
        if (n >= m.practice_questions.length) onChanged()
      }
    } catch (e) {
      setError(e instanceof ApiError ? e.message : t('Could not check the answer'))
    } finally {
      setBusy(false)
    }
  }

  const result = q ? results[q.id] : undefined

  return (
    <div className="min-w-0 space-y-6 animate-fade-up">
      <ConfettiLayer pieces={confetti.pieces} />
      <ol className="flex items-center gap-2" aria-label={t('Lesson steps')}>
        {steps.map((st, i) => (
          <li key={st.key} className="flex flex-1 items-center gap-2">
            <button onClick={() => setStep(i)} aria-current={i === step ? 'step' : undefined}
              className={clsx('flex w-full items-center justify-center gap-2 rounded-full px-3 py-2 text-sm font-medium transition',
                i === step ? 'bg-brand-600 text-white shadow-sm shadow-brand-600/30' : i < step ? 'bg-brand-100 text-brand-700 dark:bg-brand-500/20 dark:text-brand-200' : 'bg-black/[0.04] text-[var(--text-secondary)] dark:bg-white/[0.06]')}>
              <span className={clsx('grid size-5 place-items-center rounded-full text-xs', i === step ? 'bg-white/25' : 'bg-black/[0.06] dark:bg-white/10')}>{i < step ? <CheckCircle2 className="size-3.5" aria-hidden /> : i + 1}</span>
              {st.label}
            </button>
          </li>
        ))}
      </ol>

      {stepKey === 'learn' && <Card className="p-6">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <h2 className="text-xl font-semibold">{m.concept_name}</h2>
          <Button size="sm" variant="secondary" icon={Printer} onClick={() => setWorksheet(true)}>{t('Practice worksheet')}</Button>
        </div>
        {m.additional_reason && <div className="mt-3"><Alert tone="info">{m.additional_reason}</Alert></div>}
        {m.needs_teacher_support && (
          <div className="mt-3"><Alert tone="warning"><span className="flex items-start gap-2"><LifeBuoy className="mt-0.5 size-4 shrink-0" /> {t('This one is tricky. Do the lessons before it first, and ask your teacher to go over it with you.')}</span></Alert></div>
        )}
        <p className="mt-3 leading-relaxed text-[var(--text-secondary)]">{m.micro_explanation}</p>

        {(m.resources ?? []).map((res) => (
          <a key={res.id} href={res.url} target="_blank" rel="noopener noreferrer" className="mt-4 flex items-center gap-3 rounded-xl bg-gradient-to-r from-brand-50 to-violet-50 p-4 hover:opacity-90 dark:from-brand-900/30 dark:to-violet-900/20">
            <PlayCircle className="size-8 shrink-0 text-brand-600 dark:text-brand-300" />
            <div className="min-w-0 flex-1">
              <p className="text-sm font-medium">{res.title}</p>
              <p className="text-xs text-[var(--text-secondary)]">{res.kind === 'activity' ? t('Interactive activity') : t('Concept video')}{res.description ? ` · ${res.description}` : ''}</p>
            </div>
            <ExternalLink className="size-4 shrink-0 text-[var(--text-secondary)]" />
          </a>
        ))}

        {(m.guided_activities ?? []).length > 0 && (
          <div className="mt-5">
            <p className="flex items-center gap-1.5 text-sm font-semibold"><Hand className="size-4" /> {t('Try this')}</p>
            <ul className="mt-2 space-y-2">
              {m.guided_activities!.map((a, i) => (
                <li key={i} className="rounded-xl bg-black/[0.03] p-3 text-sm dark:bg-white/[0.04]">
                  <p>{a.activity}</p>
                  {a.success_looks_like && <p className="mt-1 text-xs text-[var(--text-secondary)]">{t("You've got it when: {text}", { text: a.success_looks_like })}</p>}
                </li>
              ))}
            </ul>
          </div>
        )}

        {(m.watch_out_for ?? []).length > 0 && (
          <div className="mt-5">
            <p className="flex items-center gap-1.5 text-sm font-semibold"><CircleAlert className="size-4" /> {t('Common slips to watch for')}</p>
            <ul className="mt-2 list-disc space-y-1 pl-5 text-sm text-[var(--text-secondary)]">{m.watch_out_for!.map((w, i) => <li key={i}>{w}</li>)}</ul>
          </div>
        )}
        <div className="mt-6 flex justify-end">
          <Button onClick={() => setStep(step + 1)}>{hasExamples ? t('See an example') : t('Start practising')} <ArrowRight className="size-4" /></Button>
        </div>
      </Card>}
      {worksheet && <Worksheet conceptId={m.concept_id} onClose={() => setWorksheet(false)} />}

      {stepKey === 'examples' && <Card className="divide-y divide-black/5 dark:divide-white/5">
        <p className="px-6 py-4 font-semibold">{m.worked_examples.length === 1 ? t('Worked example') : t('Worked examples')}</p>
        {m.worked_examples.map((we, i) => (
          <div key={i}>
            <button className="flex w-full items-center justify-between px-6 py-3 text-left text-sm font-medium" onClick={() => setOpenExample(openExample === i ? null : i)} aria-expanded={openExample === i}>
              <span>{we.from_your_test && <Pill className="mr-2">{t('From your skill check')}</Pill>}{we.problem}</span>
              <ChevronDown className={clsx('size-4 transition', openExample === i && 'rotate-180')} />
            </button>
            {openExample === i && (
              <div className="px-6 pb-4 text-sm">
                <ol className="space-y-1.5 text-[var(--text-secondary)]">{we.step_by_step.map((s, j) => <li key={j}>{s}</li>)}</ol>
                <p className="mt-2 font-medium">{t('Answer: {text}', { text: we.solution })}</p>
              </div>
            )}
          </div>
        ))}
        <div className="flex justify-end px-6 py-4">
          <Button onClick={() => setStep(step + 1)}>{t('Now you try')} <ArrowRight className="size-4" /></Button>
        </div>
      </Card>}

      {stepKey !== 'practice' ? null : m.practice_questions.length === 0 ? (
        <Card className="p-6">
          <p className="font-semibold">{t('Practice')}</p>
          <p className="mt-2 text-sm text-[var(--text-secondary)]">{t('Practice questions for this topic are still being written and checked. For now, read the lesson and examples again, or ask the tutor to quiz you.')}</p>
        </Card>
      ) : (
      <Card className="p-6">
        <div className="mb-5 flex flex-wrap items-center justify-between gap-3">
          <p className="flex items-center gap-2 font-semibold">
            {t('Practice')}
            {streak >= 2 && <span key={streak} className="inline-flex animate-pop items-center gap-1 rounded-full bg-gradient-to-r from-orange-400 to-rose-500 px-2.5 py-0.5 text-xs font-semibold text-white" aria-live="polite"><Flame className="size-3" aria-hidden /> {t('{n} in a row!', { n: streak })}</span>}
          </p>
          <div className="flex flex-wrap gap-1 rounded-xl bg-black/[0.04] p-1 dark:bg-white/[0.06]">
            {m.practice_questions.map((pq, i) => {
              const r = results[pq.id]
              return (
                <button key={pq.id} onClick={() => setTier(i)} aria-pressed={tier === i} className={clsx('flex items-center gap-1 rounded-lg px-3 py-1 text-xs capitalize', tier === i ? 'bg-[var(--surface-1)] font-medium shadow-sm' : 'text-[var(--text-secondary)]')}>
                  {r && (r.is_correct ? <CheckCircle2 className="size-3 text-[var(--status-good)]" aria-label={t('Right')} /> : <span className="size-1.5 rounded-full bg-[var(--status-critical)]" aria-label={t('Not yet')} />)}
                  <span className="text-[var(--text-secondary)]">{t('Q{n}', { n: i + 1 })}</span> {t(pq.difficulty)}
                </button>
              )
            })}
          </div>
        </div>

        {done === m.practice_questions.length && (
          <div className="mb-5 flex animate-pop flex-wrap items-center gap-4 rounded-2xl bg-gradient-to-r from-amber-100 via-orange-50 to-rose-50 p-5 dark:from-amber-500/15 dark:via-orange-500/10 dark:to-rose-500/10">
            <span className="grid size-14 shrink-0 place-items-center rounded-2xl bg-gradient-to-br from-amber-400 to-orange-500 text-white shadow-md"><Trophy className="size-7" /></span>
            <div className="min-w-0 flex-1">
              <p className="text-lg font-bold">{t('Lesson complete!')} 🎉</p>
              <p className="text-sm text-[var(--text-secondary)]">
                {t('{correct}/{done} right', { correct, done })}
                <span className="ml-2" aria-label={t('{correct} of {done} stars', { correct, done })}>{Array.from({ length: done }, (_, i) => <Star key={i} className={clsx('inline size-4', i < correct ? 'fill-amber-400 text-amber-400' : 'text-black/20 dark:text-white/20')} aria-hidden />)}</span>
              </p>
              <p className="mt-0.5 text-sm">{correct === done ? t('A perfect score — you’ve got this one!') : t('Great persistence. Every mistake you fixed here is one you won’t make again.')}</p>
            </div>
            {onNext && next && <Button onClick={onNext}>{t('Next: {name}', { name: next.concept_name })} <ArrowRight className="size-4" /></Button>}
          </div>
        )}

        {q && (
          <>
            <QuestionCard question={q} selected={selected[q.id] ?? null} onSelect={(id) => setSelected({ ...selected, [q.id]: id })} feedback={result ? { correct_option_id: result.correct_option_id, is_correct: result.is_correct } : null} />
            {result && (
              <div className="mt-4 animate-bounce-in">
                <Alert tone={result.is_correct ? 'success' : 'warning'}>
                  <p className="font-medium">{result.is_correct ? cheerRight(q.id) : cheerWrong(q.id)}</p>
                  {result.rationale && <p className="mt-1">{result.rationale}</p>}
                  {result.solution_steps.length > 0 && <ol className="mt-2 list-decimal space-y-0.5 pl-5">{result.solution_steps.map((s, i) => <li key={i}>{s}</li>)}</ol>}
                </Alert>
              </div>
            )}
            {error && <div className="mt-4"><Alert tone="error">{error}</Alert></div>}
            <div className="mt-5 flex justify-end gap-2">
              {!result ? (
                <Button onClick={check} loading={busy} disabled={!selected[q.id]}>{t('Check answer')}</Button>
              ) : tier < m.practice_questions.length - 1 ? (
                <Button onClick={() => setTier(tier + 1)}>{t('Next question')} <ArrowRight className="size-4" /></Button>
              ) : null}
            </div>
          </>
        )}
      </Card>
      )}
    </div>
  )
}

interface WorksheetData { title: string; concept_name: string; questions: (PublicQuestion & { number: number })[] }

/** A printable practice worksheet for one topic. */
function Worksheet({ conceptId, onClose }: { conceptId: string; onClose: () => void }) {
  const { t } = useT()
  const ws = useApi<WorksheetData>(`/modules/worksheet/${encodeURIComponent(conceptId)}`)
  return (
    <Modal open onClose={onClose} title={t('Practice worksheet')}>
      {ws.loading && !ws.data ? <Spinner /> : ws.error ? <ErrorState error={ws.error} onRetry={ws.reload} /> : ws.data && (
        <div>
          <div className="print-area max-h-[60vh] overflow-auto pr-1">
            <h2 className="text-lg font-semibold">{ws.data.title}</h2>
            <p className="mt-1 text-sm text-[var(--text-secondary)]">{t('Name:')} ______________________ &nbsp; {t('Date:')} ____________</p>
            <ol className="mt-4 space-y-5">
              {ws.data.questions.map((q) => (
                <li key={q.id} className="avoid-break text-sm">
                  <p className="font-medium">{q.number}. {q.prompt} <span className="font-normal capitalize text-[var(--text-secondary)]">({t(q.difficulty)})</span></p>
                  <ul className="mt-2 grid gap-1 sm:grid-cols-2">
                    {q.options.map((o) => <li key={o.id}>({o.key}) {o.text}</li>)}
                  </ul>
                  <p className="mt-2 text-xs text-[var(--text-secondary)]">{t('Working:')}</p>
                  <div className="h-14 rounded-lg border border-dashed border-black/15 dark:border-white/20" />
                </li>
              ))}
            </ol>
          </div>
          <div className="mt-5 flex justify-end gap-2">
            <Button variant="secondary" onClick={onClose}>{t('Close')}</Button>
            <Button icon={Printer} onClick={() => window.print()}>{t('Print')}</Button>
          </div>
        </div>
      )}
    </Modal>
  )
}
