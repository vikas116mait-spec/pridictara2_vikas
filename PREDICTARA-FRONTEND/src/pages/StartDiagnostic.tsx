import { ChapterScope, type Coverage } from '../components/ChapterScope'
import clsx from 'clsx'
import { Check, ChevronDown, Gauge, HeartHandshake, ListChecks, Zap } from 'lucide-react'
import { useEffect, useState } from 'react'
import { useNavigate, useSearchParams } from 'react-router-dom'
import { Alert, Button, Card, IconChip, PageHeader, Segmented, Select, Textarea } from '../components/ui'
import { ApiError, get, post, qs } from '../lib/api'
import { useAuth } from '../lib/auth'
import { useApi } from '../lib/hooks'
import { useT } from '../lib/i18n'
import type { AdaptiveView, Chapter, PublicQuestion, ReasoningTask, Topic } from '../lib/types'

const labels = { mixed: 'Mixed', easy: 'Easy', medium: 'Medium', hard: 'Hard', advanced: 'Advanced' } as const
type Difficulty = keyof typeof labels
type Counts = Record<Exclude<Difficulty, 'mixed'>, number>
interface BankOptions {
  mode: string; chapter_id: string | null; concept_id: string | null; minimum: number
  chapter_ids?: string[]; grade: number; subject: string
  available: Counts; mix: Counts
  comprehensive?: { available: boolean; covers_chapters: boolean; targets: Record<string, number>; shortage: Record<string, number> }
}

interface Options { chapters: Chapter[]; topics: Topic[]; curriculum?: { board: string; curriculum_name: string; label: string } }
interface Classes { classes: { class_level: number; label: string; subjects: string[] }[] }

export default function StartDiagnostic() {
  const { user } = useAuth()
  const navigate = useNavigate()
  const { t } = useT()
  // Opened from work a teacher set: the chapter (or one topic) comes already picked.
  const [params] = useSearchParams()
  const wantChapter = params.get('chapter')
  const wantConcept = params.get('concept')
  const [pickedGrade, setGrade] = useState(Number(params.get('grade')) || user?.grade_level || 6)
  const [pickedSubject, setSubject] = useState(params.get('subject') || 'Mathematics')
  const wantedIds = params.get('chapters')
  const [coverage, setCoverage] = useState<Coverage>(wantedIds ? 'chapters' : 'one')
  const [picked, setPicked] = useState<string[]>(wantedIds?.split(',') ?? [])
  const combined = coverage !== 'one'
  function changeCoverage(next: Coverage, ids: string[]) {
    setCoverage(next)
    setPicked(ids)
    setScope('chapter')
    setFormat('full')
    setDifficulty('mixed')
    setError(null)
  }
  const [scope, setScope] = useState<'chapter' | 'concept'>(wantConcept ? 'concept' : 'chapter')
  const [chapterId, setChapterId] = useState('')
  const [conceptId, setConceptId] = useState(wantConcept ?? '')
  const [format, setFormat] = useState<'adaptive' | 'full'>('full')
  const [wantAllSkills, setWantAllSkills] = useState(true)
  const [difficulty, setDifficulty] = useState<Difficulty>('mixed')
  const [note, setNote] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const classes = useApi<Classes>('/curriculum/classes-and-subjects')
  // An account made when more classes were offered may still name one that is gone: use the first offered class.
  const offered = classes.data?.classes.map((c) => c.class_level) ?? []
  const grade = !offered.length || offered.includes(pickedGrade) ? pickedGrade : offered[0]
  const subjects = classes.data?.classes.find((c) => c.class_level === grade)?.subjects ?? [pickedSubject]
  const subject = subjects.includes(pickedSubject) ? pickedSubject : subjects[0] ?? 'Mathematics'
  const options = useApi<Options>('/onboarding/options' + qs({ grade, subject }))
  const optionsReady = Boolean(options.data) && !options.loading && !classes.loading

  useEffect(() => {
    const chapters = options.data?.chapters ?? []
    const wanted = wantConcept ? options.data?.topics.find((t) => t.id === wantConcept)?.chapter_id : wantChapter
    setChapterId(chapters.find((c) => c.id === wanted)?.id ?? chapters[0]?.id ?? '')
  }, [options.data, wantChapter, wantConcept])
  // Topics are picked inside the chosen chapter, so the list stays short and every topic can be reached.
  const topics = (options.data?.topics ?? []).filter((t) => t.chapter_id === chapterId)
  const topicId = topics.some((t) => t.id === conceptId) ? conceptId : topics[0]?.id ?? ''

  const chapters = options.data?.chapters ?? []
  const ids = chapters.filter(c => picked.includes(c.id)).map(c => c.id)
  const mode = coverage === 'one' ? scope : coverage
  const target = combined ? { chapter_ids: coverage === 'chapters' ? ids.join(',') : undefined }
    : scope === 'chapter' ? { chapter_id: chapterId } : { concept_id: topicId }
  const ready = optionsReady && !options.error && (combined
    ? ids.length >= 2 && ids.length <= 20 && ids.length === picked.length
    : scope === 'chapter' ? Boolean(chapterId) : Boolean(topicId))
  const bank = useApi<BankOptions>(ready ? `/diagnostic/bank-options${qs({ mode, grade, subject, ...target })}` : null)
  // Only start with counts that match the current selection, even during quick changes.
  const stats = ready && !bank.error && !bank.loading && bank.data?.mode === mode
    && (combined ? bank.data.grade === grade && bank.data.subject === subject
      && bank.data.chapter_ids?.length === ids.length && ids.every(id => bank.data?.chapter_ids?.includes(id))
      : scope === 'chapter' ? bank.data.chapter_id === chapterId : bank.data.concept_id === topicId)
    ? bank.data : null
  const mix = stats?.mix
  const counts = { mixed: mix ? mix.easy + mix.medium + mix.hard + (mix.advanced ?? 0) : 0, ...stats?.available }
  const chosen = format === 'adaptive' ? 'mixed' : difficulty
  const plan = format === 'full' && mode !== 'concept' && chosen === 'mixed' ? stats?.comprehensive : undefined
  const comprehensive = !!plan?.available && wantAllSkills
  const canStart = !!stats && (counts[chosen] ?? 0) >= stats.minimum

  async function start() {
    if (!canStart || busy) return
    setBusy(true)
    setError(null)
    const learning_difficulty_note = note.trim() || undefined
    try {
      if (format === 'adaptive') {
        const view = await post<AdaptiveView>('/diagnostic/adaptive/start', { mode, grade, subject, ...target, difficulty: 'mixed', learning_difficulty_note })
        navigate(`/test/adaptive/${view.session_id}`)
      } else {
        const gen = await get<{ session_id: string; questions: PublicQuestion[]; written_task?: { prompt: string }; reasoning_tasks?: Record<string, ReasoningTask> }>(`/diagnostic/generate${qs({ mode, grade, subject, ...target, difficulty: chosen, comprehensive: comprehensive || undefined, learning_difficulty_note })}`)
        sessionStorage.setItem(`classic:${gen.session_id}`, JSON.stringify({ questions: gen.questions, written_task: gen.written_task, reasoning_tasks: gen.reasoning_tasks, subject, grade }))
        navigate(`/test/classic/${gen.session_id}`)
      }
    } catch (e) {
      if (e instanceof ApiError && e.status === 409) bank.reload()
      setError(e instanceof ApiError ? e.message : t('Could not start the skill check'))
      setBusy(false)
    }
  }

  const extrasChosen = scope === 'concept' || format === 'adaptive' || note.trim() !== ''

  return (
    <div className="mx-auto max-w-2xl">
      <PageHeader eyebrow={t('Skill check')} title={t('Which chapter do you want to check?')} subtitle={t("We'll find out what you already know and what to learn next.")} />

      <div className="mb-5 animate-fade-up">
        <Alert tone="success" icon={HeartHandshake}><strong>{t('This is not an exam.')}</strong> {t('No marks, no pass or fail. Take your time. A wrong answer is useful: it shows us exactly how to help.')}</Alert>
      </div>

      <Card className="p-5 animate-fade-up sm:p-6">
        <fieldset disabled={busy} className="min-w-0 space-y-5">
        <div className={clsx('grid grid-cols-1 gap-3', subjects.length > 1 && 'min-[420px]:grid-cols-2')}>
          <Select label={t('Class')} value={grade} onChange={(e) => { setGrade(Number(e.target.value)); changeCoverage('one', []) }}>
            {(classes.data?.classes ?? [{ class_level: 6, label: 'Grade 6' }]).map((c) => <option key={c.class_level} value={c.class_level}>{c.label}</option>)}
          </Select>
          {subjects.length > 1 && (
            <Select label={t('Subject')} value={subject} onChange={(e) => { setSubject(e.target.value); changeCoverage('one', []) }}>
              {subjects.map((s) => <option key={s}>{s}</option>)}
            </Select>
          )}
        </div>

        {options.error && <Alert tone="error">{options.error.message} <Button onClick={options.reload}>{t('Try again')}</Button></Alert>}
        <ChapterScope chapters={chapters} value={coverage} selected={ids} onChange={changeCoverage} />
        {!combined && <Select label={t('Chapter')} value={chapterId} onChange={(e) => { setChapterId(e.target.value); setDifficulty('mixed'); setError(null) }} disabled={!options.data}>
          {options.data?.chapters.map((c) => <option key={c.id} value={c.id}>{t('Ch {n}: {name}', { n: c.number, name: c.name })}</option>)}
        </Select>}
        {optionsReady && options.data?.chapters.length === 0 && <p className="-mt-2 text-sm text-muted">{t('No chapters have been added for this class and subject yet.')}</p>}

        {ready && <div className="space-y-2">
          {format === 'full' && <p className="text-sm font-semibold">{t('Question bank difficulty')}</p>}
          {bank.error ? <Alert tone="error">{bank.error.message} <Button variant="secondary" size="sm" onClick={bank.reload}>{t('Try again')}</Button></Alert>
            : !stats || !mix ? <p className="text-sm text-muted" role="status">{t('Loading…')}</p> : <>
              {format === 'full' && <div className="grid grid-cols-2 gap-2 sm:grid-cols-5" role="group" aria-label={t('Question bank difficulty')}>
                {(Object.keys(labels) as Difficulty[]).map(level => {
                  const count = counts[level] ?? 0
                  const selected = chosen === level
                  return <button key={level} type="button" aria-pressed={selected} disabled={busy || count < stats.minimum}
                    onClick={() => { setDifficulty(level); setError(null) }}
                    className={clsx('flex min-h-16 flex-col items-center justify-center rounded-xl border-2 px-1 py-2 text-sm disabled:opacity-55',
                      selected ? 'border-brand-500 bg-brand-50 text-brand-800 dark:bg-brand-500/15 dark:text-brand-200' : 'border-line bg-surface hover:enabled:border-brand-400')}>
                    <strong>{t(labels[level])}</strong><span className="text-xs">{t('{n} questions', { n: comprehensive && level === 'mixed' ? 20 : count })}</span>
                  </button>
                })}
              </div>}
              {plan && <div className="rounded-xl border border-line bg-surface-2 p-3 text-sm">
                <label className="flex min-h-10 items-center gap-3 font-semibold">
                  <input type="checkbox" className="size-5 shrink-0 accent-blue-600" checked={comprehensive} disabled={busy || !plan.available}
                    onChange={e => setWantAllSkills(e.target.checked)} />
                  {t('Comprehensive · All six thinking skills')}
                </label>
                {comprehensive && <p className="mt-1 leading-relaxed">{Object.entries(plan.targets).map(([skill, count]) =>
                  count + ' ' + t(skill[0].toUpperCase() + skill.slice(1))).join(' · ')}</p>}
                {comprehensive && <p className="mt-2 text-sm text-muted">{t('Four questions also invite you to explain your thinking. Your teacher can give feedback on each step.')}</p>}
                {!plan.available && <p className="text-muted">{t('Standard test only. More approved questions are needed.')} {Object.entries(plan.shortage).map(([skill, count]) =>
                  count + ' ' + t(skill[0].toUpperCase() + skill.slice(1))).join(' · ')} {!plan.covers_chapters && t('Try fewer chapters.')}</p>}
              </div>}
              <p className="text-sm leading-relaxed text-muted" aria-live="polite">
                {combined && !counts.mixed ? t('Every chapter needs approved questions. Try fewer chapters or ask your teacher.')
                  : !canStart ? t('At least {n} questions are needed. Try Mixed or another chapter.', { n: stats.minimum })
                  : format === 'adaptive' ? t('Questions come from the bank and adjust to your answers.')
                    : comprehensive ? t('19 multiple-choice questions and one written task worth 5%. A teacher marks the written task.')
                    : chosen === 'mixed' ? t('{easy} easy · {medium} medium · {hard} hard · {advanced} advanced', { ...mix, advanced: mix?.advanced ?? 0 })
                      : t('Every question will be at your selected level.')}
              </p>
              {format === 'full' && canStart && Object.values(stats.available).some(n => n < stats.minimum) &&
                <p className="text-xs text-muted">{t('A level needs at least {n} questions to open.', { n: stats.minimum })}</p>}
            </>}
        </div>}

        <details className="group rounded-2xl border border-line bg-surface-2/60" open={extrasChosen || undefined}>
          <summary className="flex min-h-12 cursor-pointer list-none items-center gap-2 rounded-2xl px-4 py-3 text-sm font-semibold [&::-webkit-details-marker]:hidden">
            <span className="flex-1">{t('More choices')}</span>
            <span className="text-xs font-medium text-muted">{extrasChosen ? t('changed') : t('optional')}</span>
            <ChevronDown className="size-4 text-muted transition-transform group-open:rotate-180" />
          </summary>
          <div className="space-y-5 border-t border-line p-4">
            {!combined && <><div>
              <p className="mb-2 text-sm font-medium">{t('What to check')}</p>
              <Segmented
                kind="choice"
                fullWidth
                label={t('What to check')}
                value={scope}
                onChange={v => { setScope(v); setDifficulty('mixed'); setError(null) }}
                options={[{ value: 'chapter', label: t('The whole chapter') }, { value: 'concept', label: t('Just one topic') }]}
              />
              {scope === 'concept' && (
                <div className="mt-3">
                  <Select label={t('Topic')} value={topicId} onChange={(e) => { setConceptId(e.target.value); setDifficulty('mixed'); setError(null) }} disabled={!options.data || topics.length === 0}>
                    {topics.length === 0 && <option value="">{t('No topics in this chapter yet')}</option>}
                    {topics.map((t) => <option key={t.id} value={t.id}>{t.name}</option>)}
                  </Select>
                </div>
              )}
            </div>

            <div>
              <p className="mb-2 text-sm font-medium">{t('How to answer')}</p>
              <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                <FormatCard current={format} onPick={setFormat} value="full" icon={ListChecks} title={t('All questions together')} badge={t('Usual')} desc={t('See every question. You can go back and change answers.')} />
                <FormatCard current={format} onPick={setFormat} value="adaptive" icon={Gauge} title={t('One at a time')} desc={t('Each answer helps choose the next question.')} />
              </div>
            </div></>}

            <Textarea
              label={t('Anything you find tricky?')}
              placeholder={t('For example: I get confused when the bottom numbers are different.')}
              rows={2}
              maxLength={2000}
              value={note}
              onChange={(e) => setNote(e.target.value)}
            />
          </div>
        </details>

        {error && <Alert tone="error">{error}</Alert>}
        <div className="space-y-2.5 pt-1">
          <Button size="lg" className="w-full justify-center" icon={Zap} onClick={start} loading={busy} disabled={!canStart}>{t('Start my skill check')}</Button>
          <p className="text-center text-sm text-muted" aria-live="polite">{busy ? t('Picking questions from the bank…') : t('Up to 20 questions · no timer · you can stop and come back')}</p>
        </div>
        </fieldset>
      </Card>
    </div>
  )
}

function FormatCard({ value, current, onPick, icon: Icon, title, desc, badge }: {
  value: 'adaptive' | 'full'; current: 'adaptive' | 'full'; onPick: (v: 'adaptive' | 'full') => void
  icon: typeof Zap; title: string; desc: string; badge?: string
}) {
  const active = current === value
  return (
    <button
      type="button"
      onClick={() => onPick(value)}
      aria-pressed={active}
      className={clsx(
        'relative flex items-start gap-3 rounded-2xl border-2 bg-surface p-4 text-left transition sm:flex-col sm:gap-0 sm:p-5',
        active ? 'border-brand-500 shadow-md shadow-brand-500/10' : 'border-line hover:border-line-strong',
      )}
    >
      <IconChip icon={Icon} tone={active ? 'brand' : 'violet'} />
      <span className="min-w-0 flex-1 pr-6 sm:mt-3 sm:pr-0">
        <span className="flex flex-wrap items-center gap-2 font-semibold">
          {title}
          {badge && <span className="rounded-full bg-brand-50 px-2 py-0.5 text-[10px] font-bold uppercase tracking-wide text-brand-700 dark:bg-brand-500/15 dark:text-brand-200">{badge}</span>}
        </span>
        <span className="mt-1 block text-sm text-muted">{desc}</span>
      </span>
      <span aria-hidden className={clsx('absolute right-3 top-3 grid size-5 place-items-center rounded-full transition', active ? 'scale-100 bg-brand-600 text-white' : 'scale-0')}>
        <Check className="size-3.5" strokeWidth={3} />
      </span>
    </button>
  )
}
