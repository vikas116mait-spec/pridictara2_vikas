import clsx from 'clsx'
import { CheckCircle2, CircleHelp, Clock, Lightbulb, XCircle } from 'lucide-react'
import { useEffect } from 'react'
import { duration, UNSURE } from '../lib/format'
import { useT } from '../lib/i18n'
import type { PublicQuestion } from '../lib/types'
import { useTutor } from './Tutor'
import { Pill } from './ui'

const CATEGORY_LABEL: Record<string, string> = {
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
        <Pill>{question.concept_name}</Pill>
        <Pill>{CATEGORY_LABEL[question.category] ? t(CATEGORY_LABEL[question.category]) : question.category}</Pill>
        <Pill className="capitalize">{t(question.difficulty)}</Pill>
        {seconds !== undefined && (
          <span className="tabular ml-auto flex items-center gap-1 text-sm text-[var(--text-secondary)]"><Clock className="size-4" /> {duration(seconds)}</span>
        )}
      </div>
      <h2 className="text-xl font-semibold leading-relaxed">{cleanPrompt(question.prompt)}</h2>

      <div className="mt-6 grid gap-3" role="radiogroup" aria-label={t('Answer options')}>
        {question.options.map((o) => {
          const isSel = selected === o.id
          const isRight = feedback?.correct_option_id === o.id
          const isWrongSel = feedback && isSel && !feedback.is_correct
          return (
            <button
              key={o.id}
              role="radio"
              aria-checked={isSel}
              disabled={disabled || Boolean(feedback)}
              onClick={() => onSelect(o.id)}
              className={clsx(
                'group flex items-center gap-4 rounded-2xl border-2 p-4 text-left transition active:scale-[0.99]',
                !feedback && isSel && 'border-brand-500 bg-brand-50 dark:bg-brand-900/25',
                !feedback && isSel && 'shadow-md shadow-brand-500/10',
                !feedback && !isSel && 'border-black/[0.07] hover:-translate-y-0.5 hover:border-brand-300 hover:bg-black/[0.02] hover:shadow-sm dark:border-white/10 dark:hover:bg-white/[0.03]',
                isRight && 'border-emerald-500 bg-emerald-50 dark:bg-emerald-500/10',
                isWrongSel && 'border-red-400 bg-red-50 dark:bg-red-500/10',
                feedback && !isRight && !isWrongSel && 'border-black/[0.05] opacity-60 dark:border-white/5',
              )}
            >
              <span key={isSel || isRight ? 'on' : 'off'} className={clsx(
                'grid size-8 shrink-0 place-items-center rounded-lg text-sm font-semibold transition-colors',
                (isSel || isRight) && 'animate-pop',
                isSel && !feedback ? 'bg-gradient-to-br from-brand-500 to-violet-600 text-white' : isRight ? 'bg-emerald-500 text-white' : 'bg-black/[0.05] dark:bg-white/10',
              )}>{o.key}</span>
              <span className="flex-1">{o.text}</span>
              {isRight && <CheckCircle2 className="size-5 text-[var(--status-good)]" aria-label={t('Correct answer')} />}
              {isWrongSel && <XCircle className="size-5 text-[var(--status-critical)]" aria-label={t('Your answer')} />}
            </button>
          )
        })}
      </div>

      {allowUnsure && !feedback && (
        <button
          role="radio"
          aria-checked={selected === UNSURE}
          disabled={disabled}
          onClick={() => onSelect(UNSURE)}
          className={clsx(
            'mt-3 flex w-full items-center gap-3 rounded-2xl border-2 border-dashed p-3 text-left text-sm transition',
            selected === UNSURE ? 'border-amber-400 bg-amber-50 font-medium dark:bg-amber-500/10' : 'border-black/10 text-[var(--text-secondary)] hover:border-amber-300 dark:border-white/15',
          )}
        >
          <CircleHelp className="size-5 shrink-0 text-amber-500" />
          <span className="flex-1">{t("I'm not sure")}<span className="block text-xs font-normal text-[var(--text-secondary)]">{t('Better than guessing: it tells your teacher what to explain.')}</span></span>
        </button>
      )}

      {showHint && (
        <button
          onClick={() => { onHint?.(); tutor.open({ question_id: question.id, concept_id: question.concept_id, concept_name: question.concept_name, question_title: question.concept_name, selected_option_id: selected ?? undefined, starter: feedback ? t('Why is this the answer?') : t('Can I have a hint?') }) }}
          className="mt-4 inline-flex items-center gap-1.5 text-sm font-medium text-brand-600 hover:underline dark:text-brand-300"
        >
          <Lightbulb className="size-4" /> {feedback ? t('Explain this to me') : t('Get a hint')}
        </button>
      )}
      <p className="mt-2 hidden text-xs text-[var(--text-secondary)] sm:block">{t('Tip: press A–D or 1–4 to answer.')}</p>

    </div>
  )
}
