import clsx from 'clsx'
import { Gauge, HeartHandshake, ListChecks, Zap } from 'lucide-react'
import { useEffect, useState } from 'react'
import { useNavigate, useSearchParams } from 'react-router-dom'
import { Alert, Button, Card, PageHeader, Select, Textarea } from '../components/ui'
import { ApiError, get, post, qs } from '../lib/api'
import { useAuth } from '../lib/auth'
import { useApi } from '../lib/hooks'
import { useT } from '../lib/i18n'
import type { AdaptiveView, Chapter, PublicQuestion, Topic } from '../lib/types'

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
  const [grade, setGrade] = useState(Number(params.get('grade')) || user?.grade_level || 6)
  const [subject, setSubject] = useState('Mathematics')
  const [scope, setScope] = useState<'chapter' | 'concept'>(wantConcept ? 'concept' : 'chapter')
  const [chapterId, setChapterId] = useState('')
  const [conceptId, setConceptId] = useState(wantConcept ?? '')
  const [format, setFormat] = useState<'adaptive' | 'full'>('full')
  const [note, setNote] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const classes = useApi<Classes>('/curriculum/classes-and-subjects')
  const options = useApi<Options>(`/onboarding/options${qs({ grade, subject })}`)
  const subjects = classes.data?.classes.find((c) => c.class_level === grade)?.subjects ?? ['Mathematics']
  // The chosen subject may not exist in the new grade: fall back to one that does, so what is shown is what is sent.
  const subjectValid = subjects.includes(subject)
  useEffect(() => {
    if (!subjectValid) setSubject(subjects[0] ?? 'Mathematics')
  }, [subjectValid, subjects])
  // Options still belong to the previous grade/subject while the new ones load: no starting until they match.
  const optionsReady = Boolean(options.data) && !options.loading && subjectValid

  useEffect(() => {
    const chapters = options.data?.chapters ?? []
    const wanted = wantConcept ? options.data?.topics.find((t) => t.id === wantConcept)?.chapter_id : wantChapter
    setChapterId(chapters.find((c) => c.id === wanted)?.id ?? chapters[0]?.id ?? '')
  }, [options.data, wantChapter, wantConcept])
  // Topics are picked inside the chosen chapter, so the list stays short and every topic can be reached.
  const topics = (options.data?.topics ?? []).filter((t) => t.chapter_id === chapterId)
  const topicId = topics.some((t) => t.id === conceptId) ? conceptId : topics[0]?.id ?? ''

  async function start() {
    setBusy(true)
    setError(null)
    const target = scope === 'chapter' ? { chapter_id: chapterId } : { concept_id: topicId }
    const learning_difficulty_note = note.trim() || undefined
    try {
      if (format === 'adaptive') {
        const view = await post<AdaptiveView>('/diagnostic/adaptive/start', { mode: scope, grade, subject, ...target, learning_difficulty_note })
        navigate(`/test/adaptive/${view.session_id}`)
      } else {
        const gen = await get<{ session_id: string; questions: PublicQuestion[] }>(`/diagnostic/generate${qs({ mode: scope, grade, subject, ...target, learning_difficulty_note })}`)
        sessionStorage.setItem(`classic:${gen.session_id}`, JSON.stringify({ questions: gen.questions, subject, grade }))
        navigate(`/test/classic/${gen.session_id}`)
      }
    } catch (e) {
      setError(e instanceof ApiError ? e.message : t('Could not start the skill check'))
      setBusy(false)
    }
  }

  const extrasChosen = scope === 'concept' || format === 'adaptive' || note.trim() !== ''
  const canStart = optionsReady && (scope === 'chapter' ? Boolean(chapterId) : Boolean(topicId))

  return (
    <div className="mx-auto max-w-2xl">
      <PageHeader eyebrow={t('Skill check')} title={t('Which chapter do you want to check?')} subtitle={t("We'll find out what you already know and what to learn next.")} />

      <div className="mb-5 flex items-start gap-3 rounded-2xl bg-emerald-50 p-4 text-sm text-emerald-900 animate-fade-up dark:bg-emerald-500/10 dark:text-emerald-100">
        <HeartHandshake className="mt-0.5 size-5 shrink-0" />
        <p><strong>{t('This is not an exam.')}</strong> {t('No marks, no pass or fail. Take your time. A wrong answer is useful: it shows us exactly how to help.')}</p>
      </div>

      <Card className="space-y-5 p-6 animate-fade-up">
        <div className={clsx('grid gap-3', subjects.length > 1 && 'grid-cols-2')}>
          <Select label={t('Class')} value={grade} onChange={(e) => setGrade(Number(e.target.value))}>
            {(classes.data?.classes ?? [{ class_level: 6, label: 'Grade 6' }]).map((c) => <option key={c.class_level} value={c.class_level}>{c.label}</option>)}
          </Select>
          {subjects.length > 1 && (
            <Select label={t('Subject')} value={subject} onChange={(e) => setSubject(e.target.value)}>
              {subjects.map((s) => <option key={s}>{s}</option>)}
            </Select>
          )}
        </div>

        <Select label={t('Chapter')} value={chapterId} onChange={(e) => setChapterId(e.target.value)} disabled={!options.data}>
          {options.data?.chapters.map((c) => <option key={c.id} value={c.id}>{t('Ch {n}: {name}', { n: c.number, name: c.name })}</option>)}
        </Select>
        {optionsReady && options.data?.chapters.length === 0 && <p className="-mt-2 text-sm text-[var(--text-secondary)]">{t('No chapters have been added for this class and subject yet.')}</p>}

        <details className="group rounded-xl border border-black/[0.06] dark:border-white/10" open={extrasChosen || undefined}>
          <summary className="flex cursor-pointer list-none items-center justify-between px-4 py-3 text-sm font-medium [&::-webkit-details-marker]:hidden">
            {t('More choices')} <span className="text-xs font-normal text-[var(--text-secondary)]">{extrasChosen ? t('changed') : t('optional')}</span>
          </summary>
          <div className="space-y-5 border-t border-black/5 p-4 dark:border-white/10">
            <div>
              <p className="mb-2 text-sm font-medium">{t('What to check')}</p>
              <div className="inline-flex rounded-xl border border-black/10 p-1 dark:border-white/15">
                {(['chapter', 'concept'] as const).map((sc) => (
                  <button key={sc} onClick={() => setScope(sc)} aria-pressed={scope === sc} className={clsx('rounded-lg px-4 py-1.5 text-sm', scope === sc ? 'bg-brand-600 text-white' : 'text-[var(--text-secondary)]')}>
                    {sc === 'chapter' ? t('The whole chapter') : t('Just one topic')}
                  </button>
                ))}
              </div>
              {scope === 'concept' && (
                <div className="mt-3">
                  <Select label={t('Topic')} value={topicId} onChange={(e) => setConceptId(e.target.value)} disabled={!options.data || topics.length === 0}>
                    {topics.length === 0 && <option value="">{t('No topics in this chapter yet')}</option>}
                    {topics.map((t) => <option key={t.id} value={t.id}>{t.name}</option>)}
                  </Select>
                </div>
              )}
            </div>

            <div>
              <p className="mb-2 text-sm font-medium">{t('How to answer')}</p>
              <div className="grid gap-3 sm:grid-cols-2">
                <FormatCard current={format} onPick={setFormat} value="full" icon={ListChecks} title={t('All questions together')} badge={t('Usual')} desc={t('See every question. You can go back and change answers.')} />
                <FormatCard current={format} onPick={setFormat} value="adaptive" icon={Gauge} title={t('One at a time')} desc={t('Questions get easier or harder as you answer.')} />
              </div>
            </div>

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
        <div className="space-y-2 pt-1">
          <Button size="lg" className="w-full justify-center" icon={Zap} onClick={start} loading={busy} disabled={!canStart}>{t('Start my skill check')}</Button>
          <p className="text-center text-sm text-[var(--text-secondary)]" aria-live="polite">{busy ? t('Getting your questions ready. This can take up to a minute.') : t('Up to 20 questions · no timer · you can stop and come back')}</p>
        </div>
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
      onClick={() => onPick(value)}
      aria-pressed={active}
      className={clsx(
        'relative rounded-2xl border-2 p-5 text-left transition',
        active ? 'border-brand-500 bg-brand-50/60 dark:bg-brand-900/20' : 'border-black/[0.06] hover:border-black/15 dark:border-white/10',
      )}
    >
      {badge && <span className="absolute right-3 top-3 rounded-full bg-gradient-to-r from-brand-600 to-violet-600 px-2 py-0.5 text-[10px] font-semibold uppercase tracking-wide text-white">{badge}</span>}
      <Icon className="size-6 text-brand-600 dark:text-brand-300" />
      <p className="mt-3 font-semibold">{title}</p>
      <p className="mt-1 text-sm text-[var(--text-secondary)]">{desc}</p>
    </button>
  )
}
