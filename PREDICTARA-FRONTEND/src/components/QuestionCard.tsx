import clsx from 'clsx'
import { CheckCircle2, CircleHelp, Clock, Lightbulb, XCircle } from 'lucide-react'
import { useEffect } from 'react'
import { duration, UNSURE } from '../lib/format'
import { useT } from '../lib/i18n'
import type { PublicQuestion } from '../lib/types'
import { useTutor } from './Tutor'
import { Pill } from './ui'

const CATEGORY_LABEL: Record<string, string> = {
  factual_recall: 'Remember',
  judgement: 'Evaluate',
  basic_understanding: 'Basic understanding',
  concept_application: 'Application',
  conceptual_reasoning: 'Reasoning',
  prerequisite_understanding: 'Prerequisite',
  higher_order_thinking: 'Higher-order thinking',
}

/** Strips the generator's "[Category • Lens]" prefix for a cleaner prompt. */
const cleanPrompt = (p: string) => p.replace(/^\[[^\]]+\]\s*/, '')

export default function QuestionCard({
  question,
  selected,
  onSelect,
  seconds,
  feedback,
  disabled,
  showHint = true,
  allowUnsure = false,
  onHint,
}: {
  question: PublicQuestion
  selected: string | null
  onSelect: (optionId: string) => void
  seconds?: number
  feedback?: { correct_option_id: string | null; is_correct: boolean } | null
  disabled?: boolean
  showHint?: boolean
  /** Show an "I'm not sure" choice under the options (selecting it sends UNSURE). */
  allowUnsure?: boolean
  /** Called when the student opens a hint, so the answer can be recorded as "with a hint". */
  onHint?: () => void
}) {
  const tutor = useTutor()
  const { t } = useT()

  // Keyboard: A-D or 1-4 picks an option.
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      // Ctrl/Cmd/Alt combinations (copy, select all, bookmarks…) are never answers.
      if (e.ctrlKey || e.metaKey || e.altKey || e.repeat) return
      if (disabled || feedback || e.target instanceof HTMLInputElement || e.target instanceof HTMLTextAreaElement || e.target instanceof HTMLSelectElement) return
      const k = e.key.toUpperCase()
      const idx = 'ABCD'.indexOf(k) >= 0 ? 'ABCD'.indexOf(k) : '1234'.indexOf(k)
      if (idx >= 0 && question.options[idx]) onSelect(question.options[idx].id)
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [question, onSelect, disabled, feedback])

  return (
    <div className="animate-fade-up" key={question.id}>
      <div className="mb-4 flex flex-wrap items-center gap-2">
        <Pill tone="brand" className="max-w-full"><span className="min-w-0 truncate" title={question.concept_name}>{question.concept_name}</span></Pill>
        <Pill>{CATEGORY_LABEL[question.category] ? t(CATEGORY_LABEL[question.category]) : question.category}</Pill>
        {!allowUnsure && question.difficulty && <Pill className="capitalize">{t(question.difficulty)}</Pill>}
        {seconds !== undefined && (
          <span className="tabular ml-auto inline-flex items-center gap-1.5 rounded-full bg-surface-3 px-2.5 py-0.5 text-xs font-semibold text-muted"><Clock className="size-3.5" /> {duration(seconds)}</span>
        )}
      </div>
      <h2 className="text-lg font-semibold leading-relaxed sm:text-xl">{cleanPrompt(question.prompt)}</h2>

      <div className="mt-6 grid gap-3" role="radiogroup" aria-label={t('Answer options')}>
        {question.options.map((o) => {
          const isSel = selected === o.id
          const isRight = feedback?.correct_option_id === o.id
          const isWrongSel = feedback && isSel && !feedback.is_correct
          return (
            <button
              key={o.id}
              type="button"
              role="radio"
              aria-checked={isSel}
              disabled={disabled || Boolean(feedback)}
              onClick={() => onSelect(o.id)}
              className={clsx(
                'group flex min-h-[3.75rem] items-center gap-3 rounded-2xl border-2 p-3 text-left text-[15px] leading-snug transition active:scale-[0.99] sm:gap-4 sm:p-4',
                !feedback && isSel && 'border-brand-500 bg-brand-50 shadow-md shadow-brand-500/10 dark:bg-brand-500/15',
                !feedback && !isSel && 'border-line bg-surface hover:border-brand-300 hover:bg-surface-2 dark:hover:border-brand-500/50',
                isRight && 'border-emerald-500 bg-emerald-50 dark:bg-emerald-500/10',
                isWrongSel && 'border-red-400 bg-red-50 dark:bg-red-500/10',
                feedback && !isRight && !isWrongSel && 'border-line opacity-60',
              )}
            >
              <span key={isSel || isRight ? 'on' : 'off'} className={clsx(
                'grid size-9 shrink-0 place-items-center rounded-xl text-sm font-bold transition-colors',
                (isSel || isRight) && 'animate-pop',
                isSel && !feedback ? 'bg-gradient-to-br from-brand-500 to-violet-600 text-white shadow-sm' : isRight ? 'bg-emerald-500 text-white' : isWrongSel ? 'bg-red-500 text-white' : 'bg-surface-3 text-muted group-hover:text-ink',
              )}>{o.key}</span>
              <span className="min-w-0 flex-1">{o.text}</span>
              {isRight && <CheckCircle2 className="size-5 shrink-0 text-[var(--status-good)]" aria-label={t('Correct answer')} />}
              {isWrongSel && <XCircle className="size-5 shrink-0 text-[var(--status-critical)]" aria-label={t('Your answer')} />}
            </button>
          )
        })}
      </div>

      {allowUnsure && !feedback && (
        <button
          type="button"
          role="radio"
          aria-checked={selected === UNSURE}
          disabled={disabled}
          onClick={() => onSelect(UNSURE)}
          className={clsx(
            'mt-3 flex w-full items-center gap-3 rounded-2xl border-2 border-dashed p-3 text-left text-sm transition',
            selected === UNSURE ? 'border-amber-400 bg-amber-50 font-semibold dark:bg-amber-500/10' : 'border-line-strong text-muted hover:border-amber-300',
          )}
        >
          <span className="grid size-9 shrink-0 place-items-center rounded-xl bg-amber-100 text-amber-600 dark:bg-amber-500/15 dark:text-amber-300"><CircleHelp className="size-5" /></span>
          <span className="flex-1">{t("I'm not sure")}<span className="block text-xs font-normal text-muted">{t('Better than guessing: it tells your teacher what to explain.')}</span></span>
        </button>
      )}

      <div className="mt-4 flex flex-wrap items-center justify-between gap-2">
        {showHint && (
          <button
            type="button"
            onClick={() => { onHint?.(); tutor.open({ question_id: question.id, concept_id: question.concept_id, concept_name: question.concept_name, question_title: question.concept_name, selected_option_id: selected ?? undefined, starter: feedback ? t('Why is this the answer?') : t('Can I have a hint?') }) }}
            className="inline-flex min-h-9 items-center gap-1.5 rounded-full bg-amber-50 px-3.5 text-sm font-semibold text-amber-800 transition hover:bg-amber-100 dark:bg-amber-500/10 dark:text-amber-200 dark:hover:bg-amber-500/20"
          >
            <Lightbulb className="size-4" /> {feedback ? t('Explain this to me') : t('Get a hint')}
          </button>
        )}
        <p className="hidden text-xs text-muted sm:block">{t('Tip: press A–D or 1–4 to answer.')}</p>
      </div>
    </div>
  )
}
