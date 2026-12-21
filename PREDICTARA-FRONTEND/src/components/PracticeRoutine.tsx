import { CircleHelp, Lightbulb, RefreshCw, Sparkles } from 'lucide-react'
import { useState } from 'react'
import QuestionCard from './QuestionCard'
import { Alert, Button } from './ui'
import { ApiError, get, post } from '../lib/api'
import { UNSURE } from '../lib/format'
import { cheerRight } from '../lib/fun'
import { useT } from '../lib/i18n'
import type { PracticeResult, PublicQuestion } from '../lib/types'

type Help = 'none' | 'hint' | 'solution'

/**
 * One practice question, taught step by step:
 *   wrong first try  -> one hint (the slip that answer usually comes from) and a second try, no answer yet;
 *   "I'm not sure"   -> the first step of the solution, then the student carries on;
 *   wrong again      -> the worked solution, then "Try a similar question" to check it can be done alone.
 * Every answer is saved with the help it had, so the record shows the move from "with help" to "on my own".
 */
export function PracticeRoutine({ moduleId, conceptId, question: q, initialHelp = 'none', seen = [], onResult }: {
  moduleId: string
  conceptId: string
  question: PublicQuestion
  initialHelp?: Help
  /** Question ids already shown in this lesson, so a "similar" question is a fresh one. */
  seen?: string[]
  onResult?: (r: PracticeResult) => void
}) {
  const { t } = useT()
  const [selected, setSelected] = useState<string | null>(null)
  const [tryNumber, setTryNumber] = useState<1 | 2>(1)
  const [help, setHelp] = useState<Help>(initialHelp)
  const [cue, setCue] = useState<string | null>(null)
  const [firstStep, setFirstStep] = useState<string | null>(null)
  const [result, setResult] = useState<PracticeResult | null>(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [fresh, setFresh] = useState<PublicQuestion | null>(null)
  const [freshNote, setFreshNote] = useState<string | null>(null)

  async function check() {
    if (!selected) return
    setBusy(true)
    setError(null)
    try {
      if (selected === UNSURE) {
        const h = await post<{ first_step: string }>('/practice/hint', { question_id: q.id })
        setFirstStep(h.first_step)
        if (help === 'none') setHelp('hint')
        setSelected(null)
        return
      }
      const r = await post<PracticeResult>('/practice/attempt', {
        module_id: moduleId, concept_id: conceptId, question_id: q.id, selected_option_id: selected,
        try_number: tryNumber, help,
      })
      if (r.can_retry) {
        setCue(r.cue ?? null)
        setTryNumber(2)
        setSelected(null)
        return
      }
      setResult(r)
      onResult?.(r)
    } catch (e) {
      setError(e instanceof ApiError ? e.message : t('Could not check the answer'))
    } finally {
      setBusy(false)
    }
  }

  async function similar() {
    setFreshNote(null)
    try {
      setFresh(await get<PublicQuestion>(`/practice/similar/${encodeURIComponent(q.id)}?exclude=${encodeURIComponent(seen.join(','))}`))
    } catch (e) {
      setFreshNote(e instanceof ApiError && e.status === 404 ? t('There is no other practice question on this topic yet. Try the next question, or ask your teacher for one.') : t('Could not load another question'))
    }
  }

  return (
    <div>
      {initialHelp === 'solution' && (
        <p className="mb-3 flex items-center gap-2 text-sm font-medium text-brand-700 dark:text-brand-300"><RefreshCw className="size-4" /> {t('Now one like it, on your own:')}</p>
      )}
      <QuestionCard question={q} selected={selected} onSelect={setSelected} allowUnsure={!result && !firstStep}
        feedback={result ? { correct_option_id: result.correct_option_id, is_correct: result.is_correct } : null}
        onHint={() => { if (help === 'none') setHelp('hint') }} />

      {firstStep && !result && (
        <div className="mt-4 animate-bounce-in"><Alert tone="info">
          <p className="flex items-center gap-1.5 font-medium"><CircleHelp className="size-4" /> {t("Here's how to start:")}</p>
          <p className="mt-1">{firstStep}</p>
          <p className="mt-1 text-xs">{t('Carry on from here and choose your answer.')}</p>
        </Alert></div>
      )}
      {cue && !result && (
        <div className="mt-4 animate-bounce-in"><Alert tone="warning">
          <p className="flex items-center gap-1.5 font-medium"><Lightbulb className="size-4" /> {t('Not quite. Have another go!')}</p>
          <p className="mt-1">{t('A common slip here: {cue}', { cue })}</p>
        </Alert></div>
      )}
      {result && (
        <div className="mt-4 animate-bounce-in">
          <Alert tone={result.is_correct ? 'success' : 'warning'}>
            <p className="font-medium">{result.is_correct ? cheerRight(q.id) : t("Here's how it works:")}</p>
            {result.is_correct && result.help_level === 'on_own' && <p className="mt-1 text-sm">{t('On your own, first time. That one is yours.')}</p>}
            {result.is_correct && result.help_level === 'after_hint' && <p className="mt-1 text-sm">{t('Right with a hint. Next time, try it without one.')}</p>}
            {result.rationale && <p className="mt-1">{result.rationale}</p>}
            {result.solution_steps.length > 0 && <ol className="mt-2 list-decimal space-y-0.5 pl-5">{result.solution_steps.map((s, i) => <li key={i}>{s}</li>)}</ol>}
          </Alert>
          {!result.is_correct && initialHelp !== 'solution' && !fresh && (
            <div className="mt-3 flex flex-wrap items-center gap-3">
              <Button variant="secondary" icon={Sparkles} onClick={similar}>{t('Try a similar question')}</Button>
              <span className="text-sm text-[var(--text-secondary)]">{t('See if you can do one on your own now.')}</span>
            </div>
          )}
          {freshNote && <p className="mt-2 text-sm text-[var(--text-secondary)]">{freshNote}</p>}
        </div>
      )}
      {error && <div className="mt-4"><Alert tone="error">{error}</Alert></div>}
      {!result && (
        <div className="mt-5 flex justify-end">
          <Button onClick={check} loading={busy} disabled={!selected}>{selected === UNSURE ? t('Show me how to start') : tryNumber === 2 ? t('Check again') : t('Check answer')}</Button>
        </div>
      )}
      {fresh && (
        <div className="mt-6 border-t border-black/5 pt-6 dark:border-white/10">
          <PracticeRoutine key={fresh.id} moduleId={moduleId} conceptId={conceptId} question={fresh} initialHelp="solution" seen={[...seen, q.id]} />
        </div>
      )}
    </div>
  )
}
