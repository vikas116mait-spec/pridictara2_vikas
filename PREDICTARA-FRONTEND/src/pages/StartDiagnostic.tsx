import clsx from 'clsx'
import { Gauge, HeartHandshake, ListChecks, Zap } from 'lucide-react'
import { useEffect, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { Alert, Button, Card, PageHeader, Select, Textarea } from '../components/ui'
import { ApiError, get, post, qs } from '../lib/api'
import { useAuth } from '../lib/auth'
import { useApi } from '../lib/hooks'
import type { AdaptiveView, Chapter, PublicQuestion, Topic } from '../lib/types'

interface Options { chapters: Chapter[]; topics: Topic[]; curriculum?: { board: string; curriculum_name: string; label: string } }
interface Classes { classes: { class_level: number; label: string; subjects: string[] }[] }

export default function StartDiagnostic() {
  const { user } = useAuth()
  const navigate = useNavigate()
  const [grade, setGrade] = useState(user?.grade_level ?? 6)
  const [subject, setSubject] = useState('Mathematics')
  const [scope, setScope] = useState<'chapter' | 'concept'>('chapter')
  const [chapterId, setChapterId] = useState('')
  const [conceptId, setConceptId] = useState('')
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
    setChapterId(options.data?.chapters[0]?.id ?? '')
  }, [options.data])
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
      setError(e instanceof ApiError ? e.message : 'Could not start the diagnostic')
      setBusy(false)
    }
  }

  return (
    <div className="mx-auto max-w-3xl">
      <PageHeader eyebrow="Diagnostic" title="What would you like to check?" subtitle="Pick a chapter or a single topic. We'll work out which ideas are solid and which need a little more practice." />

      <div className="mb-5 animate-fade-up">
        <Alert tone="info">
          <p className="flex items-center gap-2 font-medium"><HeartHandshake className="size-4 shrink-0" /> This is not an exam.</p>
          <p className="mt-1">There are no marks, no pass or fail, and nothing goes on a report card. The diagnostic simply shows what you already understand and what to practise next, so the lessons and practice you get are the ones <em>you</em> need. Answer honestly and take your time: a wrong answer is useful, because it tells us exactly where to help.</p>
        </Alert>
      </div>

      <Card className="space-y-6 p-6 animate-fade-up">
        <div className="grid gap-4 sm:grid-cols-3">
          <Select label="Grade" value={grade} onChange={(e) => setGrade(Number(e.target.value))}>
            {(classes.data?.classes ?? [{ class_level: 6, label: 'Grade 6' }]).map((c) => <option key={c.class_level} value={c.class_level}>{c.label}</option>)}
          </Select>
          <Select label="Subject" value={subject} onChange={(e) => setSubject(e.target.value)}>
            {subjects.map((s) => <option key={s}>{s}</option>)}
          </Select>
          <Select label="Curriculum" value="current" onChange={() => undefined} disabled={!options.data}>
            <option value="current">{options.data?.curriculum?.label ?? 'NCERT'}</option>
          </Select>
        </div>

        <div>
          <p className="mb-2 text-sm font-medium">What to check</p>
          <div className="inline-flex rounded-xl border border-black/10 p-1 dark:border-white/15">
            {(['chapter', 'concept'] as const).map((s) => (
              <button key={s} onClick={() => setScope(s)} aria-pressed={scope === s} className={clsx('rounded-lg px-4 py-1.5 text-sm', scope === s ? 'bg-brand-600 text-white' : 'text-[var(--text-secondary)]')}>
                {s === 'chapter' ? 'A whole chapter' : 'One topic'}
              </button>
            ))}
          </div>
          <div className={clsx('mt-3 grid gap-3', scope === 'concept' && 'sm:grid-cols-2')}>
            <Select label="Chapter" value={chapterId} onChange={(e) => setChapterId(e.target.value)} disabled={!options.data}>
              {options.data?.chapters.map((c) => <option key={c.id} value={c.id}>Ch {c.number}: {c.name}</option>)}
            </Select>
            {scope === 'concept' && (
              <Select label="Topic" value={topicId} onChange={(e) => setConceptId(e.target.value)} disabled={!options.data || topics.length === 0}>
                {topics.length === 0 && <option value="">No topics in this chapter yet</option>}
                {topics.map((t) => <option key={t.id} value={t.id}>{t.name}</option>)}
              </Select>
            )}
          </div>
          {optionsReady && options.data?.chapters.length === 0 && <p className="mt-2 text-sm text-[var(--text-secondary)]">No chapters have been added for this grade and subject yet.</p>}
        </div>

        <div>
          <p className="mb-2 text-sm font-medium">How to take it</p>
          <div className="grid gap-3 sm:grid-cols-2">
            <FormatCard current={format} onPick={setFormat} value="full" icon={ListChecks} title="Full diagnostic" badge="Recommended" desc="Up to 20 questions across 5 kinds of thinking. Go back and forth at your own pace." />
            <FormatCard current={format} onPick={setFormat} value="adaptive" icon={Gauge} title="Adaptive" desc="15 to 20 questions, one at a time, that get harder or easier as you answer." />
          </div>
        </div>

        <Textarea
          label="Anything you find tricky? (optional)"
          placeholder="For example: I get confused when the denominators are different."
          rows={3}
          maxLength={2000}
          value={note}
          onChange={(e) => setNote(e.target.value)}
        />

        {error && <Alert tone="error">{error}</Alert>}
        <div className="flex flex-wrap items-center justify-between gap-4 border-t border-black/5 pt-5 dark:border-white/10">
          <p className="text-sm text-[var(--text-secondary)]" aria-live="polite">{busy ? 'Writing new questions just for you. This can take up to a minute.' : 'No timer and no marks. You can stop and come back.'}</p>
          <Button size="lg" icon={Zap} onClick={start} loading={busy} disabled={!optionsReady || (scope === 'chapter' ? !chapterId : !topicId)}>Start My Diagnostic</Button>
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
