import clsx from 'clsx'
import { BookOpenCheck, CheckCircle2, ChevronDown, CircleAlert, ExternalLink, Hand, LifeBuoy, PlayCircle, Printer, Trophy } from 'lucide-react'
import { useMemo, useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import QuestionCard from '../components/QuestionCard'
import { Alert, Button, Card, EmptyState, ErrorState, Modal, PageHeader, Pill, ProgressBar, Spinner } from '../components/ui'
import { ApiError, post, qs } from '../lib/api'
import { useAuth } from '../lib/auth'
import { useApi } from '../lib/hooks'
import type { Dashboard, Module, PracticeResult, PublicQuestion } from '../lib/types'

const TIERS = ['easy', 'medium', 'hard', 'advanced']

export default function PracticePage() {
  const { user } = useAuth()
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

  if (dash.error) return <ErrorState error={dash.error} onRetry={dash.reload} />
  if ((dash.loading || catalog.loading) && !catalog.data) return <Spinner />
  if (catalog.error) return <ErrorState error={catalog.error} onRetry={catalog.reload} />

  return (
    <div>
      <PageHeader eyebrow="Practice" title="Close your gaps" subtitle="Short lessons, worked examples and four levels of practice — with instant feedback." />
      {modules.length === 0 ? (
        <Card><EmptyState icon={BookOpenCheck} title="Nothing to practise yet">Take a diagnostic and your personalised modules will appear here.</EmptyState></Card>
      ) : (
        <div className="grid gap-6 lg:grid-cols-[280px_1fr]">
          <div className="space-y-2">
            {modules.map((m) => (
              <button key={m.module_id} onClick={() => setParams({ concept: m.concept_id })}
                className={clsx('w-full rounded-2xl border p-4 text-left transition', active?.module_id === m.module_id ? 'border-brand-500 bg-brand-50 dark:bg-brand-900/20' : 'border-black/[0.06] bg-[var(--surface-1)] hover:border-black/15 dark:border-white/10')}>
                <div className="flex items-start justify-between gap-2">
                  <p className="text-sm font-medium">{m.concept_name}</p>
                  {m.completion_status === 'completed' && <CheckCircle2 className="size-4 shrink-0 text-[var(--status-good)]" aria-label="Completed" />}
                </div>
                <div className="mt-1.5 flex flex-wrap gap-1">
                  {m.is_additional ? <Pill>Extra support</Pill> : m.is_prerequisite && <Pill>Foundation</Pill>}
                </div>
                <ProgressBar value={m.progress_percent / 100} className="mt-3 h-1.5" label={`${m.concept_name} progress`} />
              </button>
            ))}
          </div>
          {active && <ModuleView key={active.module_id} module={active} onChanged={catalog.reload} />}
        </div>
      )}
    </div>
  )
}

function ModuleView({ module: m, onChanged }: { module: Module; onChanged: () => void }) {
  const [tier, setTier] = useState(0)
  const [selected, setSelected] = useState<Record<string, string>>({})
  const [results, setResults] = useState<Record<string, PracticeResult>>({})
  const [openExample, setOpenExample] = useState<number | null>(0)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [worksheet, setWorksheet] = useState(false)
  const q = m.practice_questions[tier]
  const done = Object.keys(results).length
  const correct = Object.values(results).filter((r) => r.is_correct).length

  async function check() {
    if (!q || !selected[q.id]) return
    setBusy(true)
    setError(null)
    try {
      const r = await post<PracticeResult>('/practice/attempt', { module_id: m.module_id, concept_id: m.concept_id, question_id: q.id, selected_option_id: selected[q.id] })
      const next = { ...results, [q.id]: r }
      setResults(next)
      const n = Object.keys(next).length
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
      setError(e instanceof ApiError ? e.message : 'Could not check the answer')
    } finally {
      setBusy(false)
    }
  }

  const result = q ? results[q.id] : undefined

  return (
    <div className="space-y-6 animate-fade-up">
      <Card className="p-6">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <h2 className="text-xl font-semibold">{m.concept_name}</h2>
          <Button size="sm" variant="secondary" icon={Printer} onClick={() => setWorksheet(true)}>Practice worksheet</Button>
        </div>
        {m.additional_reason && <div className="mt-3"><Alert tone="info">{m.additional_reason}</Alert></div>}
        {m.needs_teacher_support && (
          <div className="mt-3"><Alert tone="warning"><span className="flex items-start gap-2"><LifeBuoy className="mt-0.5 size-4 shrink-0" /> This one is proving tricky. Work through the foundation modules listed before it, and ask your teacher to go over it with you.</span></Alert></div>
        )}
        <p className="mt-3 leading-relaxed text-[var(--text-secondary)]">{m.micro_explanation}</p>

        {(m.resources ?? []).map((res) => (
          <a key={res.id} href={res.url} target="_blank" rel="noopener noreferrer" className="mt-4 flex items-center gap-3 rounded-xl bg-gradient-to-r from-brand-50 to-violet-50 p-4 hover:opacity-90 dark:from-brand-900/30 dark:to-violet-900/20">
            <PlayCircle className="size-8 shrink-0 text-brand-600 dark:text-brand-300" />
            <div className="min-w-0 flex-1">
              <p className="text-sm font-medium">{res.title}</p>
              <p className="text-xs text-[var(--text-secondary)]">{res.kind === 'activity' ? 'Interactive activity' : 'Concept video'}{res.description ? ` · ${res.description}` : ''}</p>
            </div>
            <ExternalLink className="size-4 shrink-0 text-[var(--text-secondary)]" />
          </a>
        ))}

        {(m.guided_activities ?? []).length > 0 && (
          <div className="mt-5">
            <p className="flex items-center gap-1.5 text-sm font-semibold"><Hand className="size-4" /> Try this</p>
            <ul className="mt-2 space-y-2">
              {m.guided_activities!.map((a, i) => (
                <li key={i} className="rounded-xl bg-black/[0.03] p-3 text-sm dark:bg-white/[0.04]">
                  <p>{a.activity}</p>
                  {a.success_looks_like && <p className="mt-1 text-xs text-[var(--text-secondary)]">You've got it when: {a.success_looks_like}</p>}
                </li>
              ))}
            </ul>
          </div>
        )}

        {(m.watch_out_for ?? []).length > 0 && (
          <div className="mt-5">
            <p className="flex items-center gap-1.5 text-sm font-semibold"><CircleAlert className="size-4" /> Common slips to watch for</p>
            <ul className="mt-2 list-disc space-y-1 pl-5 text-sm text-[var(--text-secondary)]">{m.watch_out_for!.map((w, i) => <li key={i}>{w}</li>)}</ul>
          </div>
        )}
      </Card>
      {worksheet && <Worksheet conceptId={m.concept_id} onClose={() => setWorksheet(false)} />}

      {m.worked_examples.length > 0 && <Card className="divide-y divide-black/5 dark:divide-white/5">
        <p className="px-6 py-4 font-semibold">Worked examples</p>
        {m.worked_examples.map((we, i) => (
          <div key={i}>
            <button className="flex w-full items-center justify-between px-6 py-3 text-left text-sm font-medium" onClick={() => setOpenExample(openExample === i ? null : i)} aria-expanded={openExample === i}>
              <span>{we.from_your_test && <Pill className="mr-2">From your diagnostic</Pill>}{we.problem}</span>
              <ChevronDown className={clsx('size-4 transition', openExample === i && 'rotate-180')} />
            </button>
            {openExample === i && (
              <div className="px-6 pb-4 text-sm">
                <ol className="space-y-1.5 text-[var(--text-secondary)]">{we.step_by_step.map((s, j) => <li key={j}>{s}</li>)}</ol>
                <p className="mt-2 font-medium">Answer: {we.solution}</p>
              </div>
            )}
          </div>
        ))}
      </Card>}

      <Card className="p-6">
        <div className="mb-5 flex flex-wrap items-center justify-between gap-3">
          <p className="font-semibold">Practice</p>
          <div className="flex gap-1 rounded-xl bg-black/[0.04] p-1 dark:bg-white/[0.06]">
            {TIERS.map((t, i) => {
              const qid = m.practice_questions[i]?.id
              const r = qid ? results[qid] : undefined
              return (
                <button key={t} onClick={() => setTier(i)} className={clsx('flex items-center gap-1 rounded-lg px-3 py-1 text-xs capitalize', tier === i ? 'bg-[var(--surface-1)] font-medium shadow-sm' : 'text-[var(--text-secondary)]')}>
                  {r && (r.is_correct ? <CheckCircle2 className="size-3 text-[var(--status-good)]" /> : <span className="size-1.5 rounded-full bg-[var(--status-critical)]" />)}
                  {t}
                </button>
              )
            })}
          </div>
        </div>

        {done === m.practice_questions.length && (
          <div className="mb-5"><Alert tone="success"><span className="flex items-center gap-2"><Trophy className="size-4" /> Module complete — {correct}/{done} correct. Nice work!</span></Alert></div>
        )}

        {q && (
          <>
            <QuestionCard question={q} selected={selected[q.id] ?? null} onSelect={(id) => setSelected({ ...selected, [q.id]: id })} feedback={result ? { correct_option_id: result.correct_option_id, is_correct: result.is_correct } : null} />
            {result && (
              <div className="mt-4">
                <Alert tone={result.is_correct ? 'success' : 'warning'}>
                  <p className="font-medium">{result.is_correct ? 'Correct! 🎉' : 'Not quite — here’s how to think about it:'}</p>
                  {result.rationale && <p className="mt-1">{result.rationale}</p>}
                  {result.solution_steps.length > 0 && <ol className="mt-2 list-decimal space-y-0.5 pl-5">{result.solution_steps.map((s, i) => <li key={i}>{s}</li>)}</ol>}
                </Alert>
              </div>
            )}
            {error && <div className="mt-4"><Alert tone="error">{error}</Alert></div>}
            <div className="mt-5 flex justify-end gap-2">
              {!result ? (
                <Button onClick={check} loading={busy} disabled={!selected[q.id]}>Check answer</Button>
              ) : tier < TIERS.length - 1 ? (
                <Button onClick={() => setTier(tier + 1)}>Next level</Button>
              ) : null}
            </div>
          </>
        )}
      </Card>
    </div>
  )
}

interface WorksheetData { title: string; concept_name: string; questions: (PublicQuestion & { number: number })[] }

/** A printable practice worksheet for one topic. */
function Worksheet({ conceptId, onClose }: { conceptId: string; onClose: () => void }) {
  const ws = useApi<WorksheetData>(`/modules/worksheet/${encodeURIComponent(conceptId)}`)
  return (
    <Modal open onClose={onClose} title="Practice worksheet">
      {ws.loading && !ws.data ? <Spinner /> : ws.error ? <ErrorState error={ws.error} onRetry={ws.reload} /> : ws.data && (
        <div>
          <div className="print-area max-h-[60vh] overflow-auto pr-1">
            <h2 className="text-lg font-semibold">{ws.data.title}</h2>
            <p className="mt-1 text-sm text-[var(--text-secondary)]">Name: ______________________ &nbsp; Date: ____________</p>
            <ol className="mt-4 space-y-5">
              {ws.data.questions.map((q) => (
                <li key={q.id} className="avoid-break text-sm">
                  <p className="font-medium">{q.number}. {q.prompt} <span className="font-normal capitalize text-[var(--text-secondary)]">({q.difficulty})</span></p>
                  <ul className="mt-2 grid gap-1 sm:grid-cols-2">
                    {q.options.map((o) => <li key={o.id}>({o.key}) {o.text}</li>)}
                  </ul>
                  <p className="mt-2 text-xs text-[var(--text-secondary)]">Working:</p>
                  <div className="h-14 rounded-lg border border-dashed border-black/15 dark:border-white/20" />
                </li>
              ))}
            </ol>
          </div>
          <div className="mt-5 flex justify-end gap-2">
            <Button variant="secondary" onClick={onClose}>Close</Button>
            <Button icon={Printer} onClick={() => window.print()}>Print</Button>
          </div>
        </div>
      )}
    </Modal>
  )
}
