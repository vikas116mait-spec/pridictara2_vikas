import clsx from 'clsx'
import { Check, ChevronDown, Gauge, HeartHandshake, ListChecks, Zap } from 'lucide-react'
import { useEffect, useState } from 'react'
import { useNavigate, useSearchParams } from 'react-router-dom'
import { Alert, Button, Card, IconChip, PageHeader, Segmented, Select, Textarea } from '../components/ui'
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
  const [pickedGrade, setGrade] = useState(Number(params.get('grade')) || user?.grade_level || 6)
  const [subject, setSubject] = useState('Mathematics')
  const [scope, setScope] = useState<'chapter' | 'concept'>(wantConcept ? 'concept' : 'chapter')
  const [chapterId, setChapterId] = useState('')
  const [conceptId, setConceptId] = useState(wantConcept ?? '')
  const [format, setFormat] = useState<'adaptive' | 'full'>('full')
  const [note, setNote] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const classes = useApi<Classes>('/curriculum/classes-and-subjects')
  // An account made when more classes were offered may still name one that is gone: use the first offered class.
  const offered = classes.data?.classes.map((c) => c.class_level) ?? []
  const grade = !offered.length || offered.includes(pickedGrade) ? pickedGrade : offered[0]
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

      <div className="mb-5 animate-fade-up">
        <Alert tone="success" icon={HeartHandshake}><strong>{t('This is not an exam.')}</strong> {t('No marks, no pass or fail. Take your time. A wrong answer is useful: it shows us exactly how to help.')}</Alert>
      </div>

      <Card className="space-y-5 p-5 animate-fade-up sm:p-6">
        <div className={clsx('grid grid-cols-1 gap-3', subjects.length > 1 && 'min-[420px]:grid-cols-2')}>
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
        {optionsReady && options.data?.chapters.length === 0 && <p className="-mt-2 text-sm text-muted">{t('No chapters have been added for this class and subject yet.')}</p>}

        <details className="group rounded-2xl border border-line bg-surface-2/60" open={extrasChosen || undefined}>
          <summary className="flex min-h-12 cursor-pointer list-none items-center gap-2 rounded-2xl px-4 py-3 text-sm font-semibold [&::-webkit-details-marker]:hidden">
            <span className="flex-1">{t('More choices')}</span>
            <span className="text-xs font-medium text-muted">{extrasChosen ? t('changed') : t('optional')}</span>
            <ChevronDown className="size-4 text-muted transition-transform group-open:rotate-180" />
          </summary>
          <div className="space-y-5 border-t border-line p-4">
            <div>
              <p className="mb-2 text-sm font-medium">{t('What to check')}</p>
              <Segmented
                kind="choice"
                fullWidth
                label={t('What to check')}
                value={scope}
                onChange={setScope}
                options={[{ value: 'chapter', label: t('The whole chapter') }, { value: 'concept', label: t('Just one topic') }]}
              />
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
              <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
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
        <div className="space-y-2.5 pt-1">
          <Button size="lg" className="w-full justify-center" icon={Zap} onClick={start} loading={busy} disabled={!canStart}>{t('Start my skill check')}</Button>
          <p className="text-center text-sm text-muted" aria-live="polite">{busy ? t('Getting your questions ready. This can take up to a minute.') : t('Up to 20 questions · no timer · you can stop and come back')}</p>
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
