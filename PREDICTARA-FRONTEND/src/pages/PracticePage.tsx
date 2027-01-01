import clsx from 'clsx'
import { ArrowRight, BookOpenCheck, Check, CheckCircle2, ChevronDown, CircleAlert, ExternalLink, Flame, Hand, LifeBuoy, PlayCircle, Printer, Star, Trophy } from 'lucide-react'
import { useEffect, useMemo, useRef, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { ConceptExample } from '../components/ConceptExample'
import { PracticeRoutine } from '../components/PracticeRoutine'
import { ConfettiLayer } from '../components/fun'
import { useConfetti } from '../lib/fun'
import { Alert, Button, Card, EmptyState, ErrorState, Modal, ModalActions, PageHeader, Pill, ProgressBar, Spinner } from '../components/ui'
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
        action={modules.length > 0 ? (
          <div className="inline-flex items-center gap-2 rounded-full bg-surface px-3.5 py-2 text-sm font-medium shadow-card ring-1 ring-line">
            <Trophy className="size-4 text-amber-500" />
            <span>{t('{done} of {total} lessons done', { done: finished, total: modules.length })}</span>
          </div>
        ) : undefined} />
      {modules.length === 0 ? (
        <Card><EmptyState icon={BookOpenCheck} title={t('Nothing to practise yet')} action={<Link to="/diagnostic/new"><Button>{t('Take a skill check')}</Button></Link>}>{t('Take a skill check and your lessons will appear here.')}</EmptyState></Card>
      ) : (
        <div className="grid grid-cols-1 gap-5 lg:grid-cols-[18rem_minmax(0,1fr)] lg:gap-6">
          <LessonPicker modules={modules} activeId={active?.module_id} onPick={(m) => setParams({ concept: m.concept_id })} />
          {active && <ModuleView key={active.module_id} module={active} next={next} onNext={next ? () => setParams({ concept: next.concept_id }) : undefined} onChanged={catalog.reload} />}
        </div>
      )}
    </div>
  )
}

/** The lesson list: a swipeable row of cards on phones and tablets, a list that stays in view on desktop. */
function LessonPicker({ modules, activeId, onPick }: { modules: Module[]; activeId?: string; onPick: (m: Module) => void }) {
  const { t } = useT()
  const row = useRef<HTMLOListElement>(null)
  const activeIdx = modules.findIndex((m) => m.module_id === activeId)
  // Keep the open lesson in view in the sideways row (only the row scrolls, never the page).
  useEffect(() => {
    const box = row.current
    const item = box?.children[activeIdx] as HTMLElement | undefined
    if (box && item && box.scrollWidth > box.clientWidth) box.scrollTo({ left: item.offsetLeft - 16, behavior: 'smooth' })
  }, [activeIdx])
  return (
    <nav aria-label={t('Lessons')} className="min-w-0 lg:sticky lg:top-6 lg:self-start">
      <ol ref={row} className="no-scrollbar relative -mx-4 flex snap-x snap-mandatory scroll-px-4 gap-2.5 overflow-x-auto px-4 pb-1 sm:-mx-6 sm:scroll-px-6 sm:px-6 lg:mx-0 lg:block lg:space-y-2 lg:overflow-visible lg:px-0 lg:pb-0">
        {modules.map((m, i) => {
          const isActive = m.module_id === activeId
          const done = m.completion_status === 'completed'
          return (
            <li key={m.module_id} className="w-[min(15rem,72vw)] shrink-0 snap-start lg:w-auto">
              <button type="button" onClick={() => onPick(m)} aria-current={isActive ? 'true' : undefined}
                className={clsx(
                  'flex h-full w-full flex-col rounded-2xl border p-3.5 text-left transition lg:p-4',
                  isActive ? 'border-brand-500 bg-brand-50/70 shadow-md shadow-brand-500/10 dark:bg-brand-500/10' : 'border-line bg-surface shadow-card hover:border-line-strong',
                )}>
                <span className="flex items-start gap-2.5">
                  <span className={clsx('grid size-7 shrink-0 place-items-center rounded-full text-xs font-bold',
                    done ? 'bg-emerald-500 text-white' : isActive ? 'bg-brand-600 text-white' : 'bg-surface-3 text-muted')}>
                    {done ? <Star className="size-3.5" aria-hidden /> : i + 1}
                  </span>
                  <span className="min-w-0 flex-1 text-sm font-semibold leading-snug line-clamp-2">{m.concept_name}</span>
                  {done && <CheckCircle2 className="size-4 shrink-0 text-[var(--status-good)]" aria-label={t('Completed')} />}
                </span>
                <span className="mb-3 mt-2 flex min-h-5 flex-wrap gap-1">
                  {m.is_additional ? <Pill tone="info">{t('Extra support')}</Pill> : m.is_prerequisite && <Pill tone="warning">{t('Building block')}</Pill>}
                </span>
                <ProgressBar value={m.progress_percent / 100} className="mt-auto h-1.5" color={done ? 'var(--status-good)' : undefined} label={t('{name} progress', { name: m.concept_name })} />
              </button>
            </li>
          )
        })}
      </ol>
    </nav>
  )
}

function ModuleView({ module: m, next, onNext, onChanged }: { module: Module; next?: Module; onNext?: () => void; onChanged: () => void }) {
  const { t } = useT()
  const [tier, setTier] = useState(0)
  const [results, setResults] = useState<Record<string, PracticeResult>>({})
  const [openExample, setOpenExample] = useState<number | null>(0)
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

  async function handleResult(r: PracticeResult) {
    if (!q) return
    setError(null)
    try {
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
      setError(e instanceof ApiError ? e.message : t('Could not save your progress'))
    }
  }

  const result = q ? results[q.id] : undefined

  return (
    <div className="min-w-0 space-y-6 animate-fade-up">
      <ConfettiLayer pieces={confetti.pieces} />
      <ol className="flex items-center gap-1.5 rounded-2xl bg-surface-3 p-1.5" aria-label={t('Lesson steps')}>
        {steps.map((st, i) => (
          <li key={st.key} className="min-w-0 flex-1">
            <button type="button" onClick={() => setStep(i)} aria-current={i === step ? 'step' : undefined}
              className={clsx('flex min-h-10 w-full items-center justify-center gap-1.5 rounded-xl px-1.5 text-[13px] font-semibold transition sm:gap-2 sm:px-2 sm:text-sm',
                i === step ? 'bg-brand-600 text-white shadow-md shadow-brand-600/25' : i < step ? 'text-brand-700 hover:bg-surface dark:text-brand-200' : 'text-muted hover:bg-surface hover:text-ink')}>
              <span className={clsx('grid size-5 shrink-0 place-items-center rounded-full text-[11px]',
                i === step ? 'bg-white/25' : i < step ? 'bg-brand-600 text-white dark:bg-brand-500' : 'bg-surface ring-1 ring-line')}>
                {i < step ? <Check className="size-3" strokeWidth={3} aria-hidden /> : i + 1}
              </span>
              <span className="truncate">{st.label}</span>
            </button>
          </li>
        ))}
      </ol>

      {stepKey === 'learn' && <Card className="p-5 sm:p-7">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <h2 className="text-xl font-bold tracking-tight sm:text-2xl">{m.concept_name}</h2>
          <Button size="sm" variant="secondary" icon={Printer} onClick={() => setWorksheet(true)}>{t('Practice worksheet')}</Button>
        </div>
        {m.additional_reason && <div className="mt-3"><Alert tone="info">{m.additional_reason}</Alert></div>}
        {m.needs_teacher_support && (
          <div className="mt-3"><Alert tone="warning" icon={LifeBuoy}>{t('This one is tricky. Do the lessons before it first, and ask your teacher to go over it with you.')}</Alert></div>
        )}
        <p className="mt-4 text-base leading-7">{m.micro_explanation}</p>
        <ConceptExample concept={m.concept_id} />

        {(m.resources ?? []).map((res) => (
          <a key={res.id} href={res.url} target="_blank" rel="noopener noreferrer" className="mt-4 flex items-center gap-3 rounded-2xl border border-brand-500/15 bg-gradient-to-r from-brand-50 to-violet-50 p-4 transition hover:border-brand-500/40 hover:shadow-md dark:from-brand-500/10 dark:to-violet-500/10">
            <span className="grid size-11 shrink-0 place-items-center rounded-xl bg-white text-brand-600 shadow-sm dark:bg-white/10 dark:text-brand-200"><PlayCircle className="size-6" /></span>
            <div className="min-w-0 flex-1">
              <p className="text-sm font-medium">{res.title}</p>
              <p className="text-xs text-muted">{res.kind === 'activity' ? t('Interactive activity') : t('Concept video')}{res.description ? ` · ${res.description}` : ''}</p>
            </div>
            <ExternalLink className="size-4 shrink-0 text-muted" />
          </a>
        ))}

        {(m.guided_activities ?? []).length > 0 && (
          <div className="mt-5">
            <p className="flex items-center gap-1.5 text-sm font-semibold"><Hand className="size-4" /> {t('Try this')}</p>
            <ul className="mt-2 space-y-2">
              {m.guided_activities!.map((a, i) => (
                <li key={i} className="flex gap-3 rounded-xl bg-surface-2 p-3 text-sm ring-1 ring-inset ring-line">
                  <span className="grid size-6 shrink-0 place-items-center rounded-full bg-surface text-xs font-bold text-brand-700 ring-1 ring-line dark:text-brand-200">{i + 1}</span>
                  <span className="min-w-0 flex-1">
                    <span className="block">{a.activity}</span>
                    {a.success_looks_like && <span className="mt-1 block text-xs text-muted">{t("You've got it when: {text}", { text: a.success_looks_like })}</span>}
                  </span>
                </li>
              ))}
            </ul>
          </div>
        )}

        {(m.watch_out_for ?? []).length > 0 && (
          <div className="mt-5">
            <p className="flex items-center gap-1.5 text-sm font-semibold"><CircleAlert className="size-4" /> {t('Common slips to watch for')}</p>
            <ul className="mt-2 list-disc space-y-1 pl-5 text-sm text-muted">{m.watch_out_for!.map((w, i) => <li key={i}>{w}</li>)}</ul>
          </div>
        )}
        <div className="mt-6 flex justify-end">
          <Button size="lg" className="w-full sm:w-auto" onClick={() => setStep(step + 1)}>{hasExamples ? t('See an example') : t('Start practising')} <ArrowRight className="size-4" /></Button>
        </div>
      </Card>}
      {worksheet && <Worksheet conceptId={m.concept_id} onClose={() => setWorksheet(false)} />}

      {stepKey === 'examples' && <Card className="divide-y divide-line">
        <p className="px-5 py-4 font-semibold sm:px-6">{m.worked_examples.length === 1 ? t('Worked example') : t('Worked examples')}</p>
        {m.worked_examples.map((we, i) => (
          <div key={i}>
            <button type="button" className="flex min-h-12 w-full items-start gap-3 px-5 py-3.5 text-left text-sm font-medium transition hover:bg-surface-2 sm:px-6" onClick={() => setOpenExample(openExample === i ? null : i)} aria-expanded={openExample === i}>
              <span className="min-w-0 flex-1">
                {we.from_your_test && <Pill tone="brand" className="mb-1.5">{t('From your skill check')}</Pill>}
                <span className="block leading-relaxed">{we.problem}</span>
              </span>
              <ChevronDown className={clsx('mt-0.5 size-4 shrink-0 text-muted transition', openExample === i && 'rotate-180')} />
            </button>
            {openExample === i && (
              <div className="px-5 pb-5 text-sm animate-fade-in sm:px-6">
                <ol className="space-y-2 border-l-2 border-brand-200 pl-4 dark:border-brand-500/30">
                  {we.step_by_step.map((st, j) => <li key={j} className="leading-relaxed text-muted">{st}</li>)}
                </ol>
                <p className="mt-3 inline-flex items-center gap-2 rounded-xl bg-emerald-50 px-3 py-2 font-semibold text-emerald-800 dark:bg-emerald-500/10 dark:text-emerald-200">
                  <CheckCircle2 className="size-4 shrink-0" aria-hidden /> {t('Answer: {text}', { text: we.solution })}
                </p>
              </div>
            )}
          </div>
        ))}
        <div className="flex justify-end px-5 py-4 sm:px-6">
          <Button size="lg" className="w-full sm:w-auto" onClick={() => setStep(step + 1)}>{t('Now you try')} <ArrowRight className="size-4" /></Button>
        </div>
      </Card>}

      {stepKey !== 'practice' ? null : m.practice_questions.length === 0 ? (
        <Card className="p-5 sm:p-6">
          <p className="font-semibold">{t('Practice')}</p>
          <p className="mt-2 text-sm text-muted">{t('Practice questions for this topic are still being written and checked. For now, read the lesson and examples again, or ask the tutor to quiz you.')}</p>
        </Card>
      ) : (
      <Card className="p-5 sm:p-7">
        <div className="mb-5 flex flex-wrap items-center justify-between gap-3">
          <p className="flex items-center gap-2 font-semibold">
            {t('Practice')}
            {streak >= 2 && <span key={streak} className="inline-flex animate-pop items-center gap-1 rounded-full bg-gradient-to-r from-orange-400 to-rose-500 px-2.5 py-0.5 text-xs font-semibold text-white" aria-live="polite"><Flame className="size-3" aria-hidden /> {t('{n} in a row!', { n: streak })}</span>}
          </p>
          <div className="no-scrollbar flex max-w-full gap-1 overflow-x-auto rounded-xl bg-surface-3 p-1">
            {m.practice_questions.map((pq, i) => {
              const r = results[pq.id]
              return (
                <button key={pq.id} type="button" onClick={() => setTier(i)} aria-pressed={tier === i} className={clsx('flex min-h-8 shrink-0 items-center gap-1.5 whitespace-nowrap rounded-lg px-3 text-xs font-semibold capitalize transition', tier === i ? 'bg-surface text-ink shadow-[0_1px_3px_rgb(15_23_42/0.12)] dark:bg-surface-2' : 'text-muted hover:text-ink')}>
                  {r && (r.is_correct ? <CheckCircle2 className="size-3 text-[var(--status-good)]" aria-label={t('Right')} /> : <span className="size-1.5 rounded-full bg-[var(--status-critical)]" aria-label={t('Not yet')} />)}
                  <span className="font-medium text-subtle">{t('Q{n}', { n: i + 1 })}</span> {pq.difficulty && t(pq.difficulty)}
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
              <p className="text-sm text-muted">
                {t('{correct}/{done} right', { correct, done })}
                <span className="ml-2" aria-label={t('{correct} of {done} stars', { correct, done })}>{Array.from({ length: done }, (_, i) => <Star key={i} className={clsx('inline size-4', i < correct ? 'fill-amber-400 text-amber-400' : 'text-black/20 dark:text-white/20')} aria-hidden />)}</span>
              </p>
              <p className="mt-0.5 text-sm">{correct === done ? t('A perfect score — you’ve got this one!') : t('Great persistence. Every mistake you fixed here is one you won’t make again.')}</p>
            </div>
            {onNext && next && <Button className="w-full sm:w-auto" onClick={onNext}><span className="truncate">{t('Next: {name}', { name: next.concept_name })}</span> <ArrowRight className="size-4 shrink-0" /></Button>}
          </div>
        )}

        {m.help_record && m.help_record.on_own + m.help_record.after_hint + m.help_record.after_solution > 0 && (
          <p className="mb-4 flex flex-wrap items-center gap-x-3 gap-y-1 text-sm text-muted">
            <span className="font-medium text-ink">{t('Your record on this topic:')}</span>
            <span>{t('right on your own {n}', { n: m.help_record.on_own })}</span>
            <span aria-hidden>·</span>
            <span>{t('after a hint {n}', { n: m.help_record.after_hint })}</span>
            <span aria-hidden>·</span>
            <span>{t('after seeing how {n}', { n: m.help_record.after_solution })}</span>
          </p>
        )}

        {q && (
          <>
            <PracticeRoutine key={q.id} moduleId={m.module_id} conceptId={m.concept_id} question={q} seen={m.practice_questions.map((x) => x.id)} onResult={handleResult} />
            {error && <div className="mt-4"><Alert tone="error">{error}</Alert></div>}
            {result && tier < m.practice_questions.length - 1 && (
              <div className="mt-5 flex justify-end">
                <Button size="lg" className="w-full sm:w-auto" onClick={() => setTier(tier + 1)}>{t('Next question')} <ArrowRight className="size-4" /></Button>
              </div>
            )}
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
    <Modal open onClose={onClose} title={t('Practice worksheet')} size="lg">
      {ws.loading && !ws.data ? <Spinner /> : ws.error ? <ErrorState error={ws.error} onRetry={ws.reload} /> : ws.data && (
        <div>
          <div className="print-area max-h-[60vh] overflow-auto pr-1">
            <h2 className="text-lg font-semibold">{ws.data.title}</h2>
            <p className="mt-1 text-sm text-muted">{t('Name:')} ______________________ &nbsp; {t('Date:')} ____________</p>
            <ol className="mt-4 space-y-5">
              {ws.data.questions.map((q) => (
                <li key={q.id} className="avoid-break text-sm">
                  <p className="font-medium">{q.number}. {q.prompt} <span className="font-normal capitalize text-muted">{q.difficulty && t(q.difficulty)}</span></p>
                  <ul className="mt-2 grid grid-cols-1 gap-1 sm:grid-cols-2">
                    {q.options.map((o) => <li key={o.id}>({o.key}) {o.text}</li>)}
                  </ul>
                  <p className="mt-2 text-xs text-muted">{t('Working:')}</p>
                  <div className="h-14 rounded-lg border border-dashed border-line-strong" />
                </li>
              ))}
            </ol>
          </div>
          <ModalActions className="mt-5">
            <Button variant="secondary" onClick={onClose}>{t('Close')}</Button>
            <Button icon={Printer} onClick={() => window.print()}>{t('Print')}</Button>
          </ModalActions>
        </div>
      )}
    </Modal>
  )
}
