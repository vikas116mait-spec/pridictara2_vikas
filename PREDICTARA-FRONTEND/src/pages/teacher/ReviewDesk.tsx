import { useEffect, useRef, useState } from 'react'
import { ArrowLeft, ArrowRight, BookOpen, Check, ChevronRight, CircleCheck, Flag, Pencil, Search } from 'lucide-react'
import { Alert, Button, Card, Input, Pill, Select, Spinner, Textarea } from '../../components/ui'
import BankClassification from './BankClassification'
import { post } from '../../lib/api'
import type { Chapter } from '../../lib/types'
import type { BankQuestion } from './CurriculumEditor'

export type ReviewQuestion = BankQuestion & {
  validation_issue?: string | null
  chapter_id: string
  concept_name: string
  reviewed_by: string
  checked_at?: string
  picked?: string
}
export type SaveReview = (question: ReviewQuestion, status: 'verified' | 'needs_revision', notes: string, picked: string) => Promise<ReviewQuestion>
interface DeskProps {
  chapters: Chapter[]
  load: (chapterId: string) => Promise<ReviewQuestion[]>
  save: SaveReview
  edit?: (q: ReviewQuestion) => void
  version?: number
  offline?: boolean
}

// Pre-checked sample answers still need a teacher's eyes, even when already in use.
function group(q: ReviewQuestion) {
  if (q.validation_issue || q.status === 'needs_revision') return 'held'
  if (q.status === 'draft') return 'draft'
  if (q.bloom_source && q.bloom_source !== 'teacher') return 'auto'
  if (!q.checked_at && (!q.reviewed_by || /^(Sample set \(|AI draft \()/.test(q.reviewed_by))) return 'auto'
  return 'approved'
}
const labels = { auto: 'Pre-approved', draft: 'To review', held: 'Held back', approved: 'Approved' }
const difficulty = ['easy', 'medium', 'hard', 'advanced']
const display = (s: string) => s.charAt(0).toUpperCase() + s.slice(1).replaceAll('_', ' ')
const unique = <T,>(values: T[]) => Array.from(new Set(values))

export default function ReviewDesk({ chapters, load, save, edit, version, offline }: DeskProps) {
  const [auto, setAuto] = useState(false)
  const [skill, setSkill] = useState('')
  type Suggestion = { bloom_level: string; learning_objective: string }
  const [suggestions, setSuggestions] = useState<Record<string, Suggestion | null>>({})
  const [id, setId] = useState('')
  const [items, setItems] = useState<ReviewQuestion[]>([])
  const [loaded, setLoaded] = useState('')
  const [failure, setFailure] = useState('')
  const [retry, setRetry] = useState(0)
  const [saving, setSaving] = useState(false)
  const [receipt, setReceipt] = useState('')
  const [status, setStatus] = useState('all')
  const [use, setUse] = useState('')
  const [level, setLevel] = useState('')
  const [topic, setTopic] = useState('')
  const [search, setSearch] = useState('')
  const [current, setCurrent] = useState('')
  const [notes, setNotes] = useState('')
  const [pick, setPick] = useState('')
  const [error, setError] = useState('')
  const box = useRef<HTMLDivElement>(null)
  const lock = useRef(false)
  const chapter = chapters.find(c => c.id === id) ?? chapters[0]
  const key = chapter ? [chapter.id, version, retry].join(':') : ''
  const chapterId = chapter?.id
  useEffect(() => {
    if (!chapterId) return
    let cancelled = false
    load(chapterId).then(rows => {
      if (!cancelled) { setItems(rows); setLoaded(key); setFailure('') }
    }, e => {
      if (!cancelled) { setFailure(e instanceof Error ? e.message : 'Could not load questions'); setLoaded(key) }
    })
    return () => { cancelled = true }
  }, [chapterId, key, load])

  const ready = key === loaded && !failure
  const rows = ready ? items : []
  const waiting = rows.filter(q => group(q) === 'draft' || group(q) === 'auto').length
  const held = rows.filter(q => group(q) === 'held').length
  const approved = rows.length - waiting - held
  const topics = Array.from(new Map(rows.map(x => [x.concept_id, x.concept_name])).entries())
    .sort(([a], [b]) => a.localeCompare(b, 'en', { numeric: true }))
  const term = search.toLowerCase().trim()
  const visible = rows.filter(q => {
    const g = group(q)
    return (status === 'all' || status === g || (status === 'waiting' && (g === 'draft' || g === 'auto')))
      && (!skill || q.bloom_level === skill)
      && (!level || q.difficulty === level) && (!use || q.use === use) && (!topic || q.concept_id === topic)
      && (!term || [q.prompt, q.id, q.concept_id, q.concept_name, ...q.options.map(o => o.text)].join(' ').toLowerCase().includes(term))
  })
  const index = Math.max(0, visible.findIndex(x => x.id === current))
  const q = visible[index]
  const requestKey = auto && !offline && q && q.bloom_source !== 'teacher' && q.bloom_source !== 'gemini'
    ? JSON.stringify([key, q.id, q.prompt, q.options.map(x => x.text)]) : ''
  const suggestion = requestKey ? suggestions[requestKey] : undefined
  const waitingForAI = !!requestKey && suggestion === undefined
  useEffect(() => {
    if (!waitingForAI) return
    const timer = window.setTimeout(() => {
      const [, , prompt, choices] = JSON.parse(requestKey)
      // Only the question text and choices leave the review screen. Responses are bound to this exact revision.
      post<Suggestion>('/knowledge-graph/bloom/suggest', {prompt, choices})
        .then(result => setSuggestions(prev => ({...prev, [requestKey]: result})))
        .catch(() => setSuggestions(prev => ({...prev, [requestKey]: null})))
    }, 450)
    return () => clearTimeout(timer)
  }, [requestKey, waitingForAI])

  if (!chapter) return <Alert>No chapters are available.</Alert>
  const byGrade = chapters.filter(c => c.class_level === chapter.class_level)
  const scope = byGrade.filter(c => c.subject === chapter.subject)
  const proposed = suggestion ? {...q, ...suggestion, bloom_source: 'gemini'} : q
  const correct = q?.options.find(o => o.is_correct)
  const match = !!pick && pick !== 'unclear' && correct?.id === pick && q.options.filter(o => o.is_correct).length === 1
  const counts: [string, string, number][] = [
    ['all','All',rows.length], ['waiting','To review',waiting], ['approved','Approved',approved], ['held','Held back',held],
  ]
  function resetQuestion(nextId = '') {
    setCurrent(nextId); setPick(''); setNotes(''); setError(''); setReceipt('')
  }
  function leave() {
    return !saving && (!notes.trim() || window.confirm('Discard your unsaved review note?'))
  }
  function changeChapter(next: string) {
    if (!leave()) return
    setId(next); setSearch(''); setTopic(''); setStatus('all'); setUse(''); setLevel(''); setSkill(''); resetQuestion()
  }
  function go(next: number) {
    if (!leave() || !visible[next]) return
    resetQuestion(visible[next].id)
    box.current?.scrollIntoView?.({ block: 'start' })
  }
  async function decide(decision: 'verified' | 'needs_revision') {
    if (!q || lock.current) return
    if (decision === 'verified' && !match) return
    if (decision === 'needs_revision' && !notes.trim()) return setError('Describe what needs correcting before holding this question back.')
    lock.current = true
    setSaving(true); setError('')
    try {
      const updated = await save(decision === 'verified' ? proposed : q, decision, notes.trim(), pick)
      if ((updated.id !== q.id && updated.original_id !== q.id) || updated.status !== decision) throw Error('The decision was not confirmed. Check the question again.')
      setItems(before => before.map(x => x.id === q.id ? updated : x))
      const next = visible[index + 1] ?? visible.find(x => x.id !== q.id && ['auto','draft'].includes(group(x)))
      resetQuestion(next?.id ?? updated.id)
      setReceipt(`${decision === 'verified' ? 'Approved' : 'Held back'} · ${q.id}${offline ? ' · Offline copy' : ''}`)
      box.current?.scrollIntoView?.({ block: 'start' })
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Could not save your review. Try again.')
    } finally { lock.current = false; setSaving(false) }
  }
  return (
    <div className="min-w-0 space-y-4">
      <fieldset disabled={saving} className="grid min-w-0 grid-cols-[minmax(0,1fr)_minmax(0,1.7fr)] gap-3 md:grid-cols-[1fr_1.4fr_3fr]">
        <Select label="Class" value={chapter.class_level} onChange={e => {
          const grade = chapters.filter(c => c.class_level === Number(e.target.value))
          changeChapter((grade.find(c => c.subject === chapter.subject) ?? grade[0]).id)
        }}>{unique(chapters.map(c => c.class_level)).map(n => <option key={n} value={n}>{n}</option>)}</Select>
        <Select label="Subject" value={chapter.subject} onChange={e => changeChapter(byGrade.find(c => c.subject === e.target.value)!.id)}>
          {unique(byGrade.map(c => c.subject)).map(s => <option key={s}>{s}</option>)}
        </Select>
        <div className="col-span-2 md:col-span-1"><Select label="Chapter" value={chapter.id} onChange={e => changeChapter(e.target.value)}>
          {scope.map(c => <option key={c.id} value={c.id}>{c.number}. {c.name}</option>)}
        </Select></div>
      </fieldset>
      {!offline && <BankClassification key={chapter.id} chapter={chapter.id} refresh={() => setRetry(n => n+1)} />}
      {!ready ? loaded !== key ? <Spinner label="Opening question bank…" /> : (
        <Card className="space-y-3 p-5"><Alert tone="error">{failure}</Alert><Button onClick={() => setRetry(n => n + 1)}>Retry</Button></Card>
      ) : <>
        <fieldset disabled={saving} className="grid min-w-0 grid-cols-2 gap-2 sm:grid-cols-4">
          {counts.map(([value,label,n]) => <button type="button" key={value} aria-pressed={status === value} onClick={() => {
            if (leave()) { setStatus(value); resetQuestion() }
          }} className={`flex min-h-12 items-center justify-between gap-2 rounded-xl border px-3 text-sm font-medium transition ${status === value ? 'border-brand-700 bg-brand-700 text-white' : 'border-line bg-surface text-muted hover:border-brand-400'}`}>
            {label}<strong className="text-base tabular">{n}</strong>
          </button>)}
        </fieldset>
        <fieldset disabled={saving} className="grid min-w-0 grid-cols-2 items-end gap-2 lg:grid-cols-[2fr_2fr_1fr_1fr]">
          <div className="relative col-span-2 min-w-0 lg:col-span-1"><Search aria-hidden className="pointer-events-none absolute bottom-3 left-3 size-4 text-muted" />
            <Input className="pl-9" aria-label="Search this chapter" placeholder="Search this chapter" value={search} onChange={e => { if (leave()) { setSearch(e.target.value); resetQuestion() } }} />
          </div>
          <div className="col-span-2 lg:col-span-1"><Select aria-label="Topic" value={topic} onChange={e => { if (leave()) { setTopic(e.target.value); resetQuestion() } }}>
            <option value="">All topics</option>{topics.map(([cid,name]) => <option key={cid} value={cid}>{cid} · {name}</option>)}
          </Select></div>
          <Select aria-label="Question use" value={use} onChange={e => { if (leave()) { setUse(e.target.value); resetQuestion() } }}>
            <option value="">Test & practice</option><option value="test">Test</option><option value="practice">Practice</option>
          </Select>
          <Select aria-label="Difficulty" value={level} onChange={e => { if (leave()) { setLevel(e.target.value); resetQuestion() } }}>
            <option value="">All levels</option>{difficulty.map(d => <option key={d} value={d}>{display(d)}</option>)}
          </Select>
        </fieldset>
        <div className="flex flex-wrap items-center gap-3">
          <select aria-label="Thinking skill" className="min-h-11 rounded-xl border border-line bg-surface px-3 text-sm" disabled={saving}
            value={skill} onChange={e => { if (leave()) { setSkill(e.target.value); resetQuestion() } }}>
            <option value="">All thinking skills</option>
            {['remember', 'understand', 'apply', 'analyse', 'evaluate'].map(k =>
              <option key={k} value={k}>{display(k)} ({rows.filter(r => r.bloom_level === k).length})</option>)}
          </select>
          {!offline && <label className="flex min-h-11 items-center gap-2 text-sm">
            <input type="checkbox" checked={auto} disabled={saving} onChange={e => setAuto(e.target.checked)} />
            Auto-suggest a skill with Gemini as I review each question
          </label>}
        </div>
        <div ref={box} className="scroll-mt-20 space-y-3">
          {receipt && <p role="status" className="flex items-center gap-2 text-sm font-medium text-brand-700 dark:text-brand-300"><CircleCheck className="size-4 shrink-0" />{receipt}</p>}
          {!q ? <Card className="space-y-3 p-7 text-center"><p>{!rows.length ? 'There are no questions in this chapter.' : 'No questions match these filters.'}</p>
            {rows.length > 0 && <Button variant="secondary" onClick={() => changeChapter(chapter.id)}>Clear filters</Button>}</Card> :
          <div className="grid min-w-0 items-start gap-4 lg:grid-cols-[minmax(0,1.65fr)_minmax(300px,1fr)]">
            <Card className="overflow-hidden">
              <div className="flex items-center justify-between gap-2 border-b border-line bg-surface-2 px-4 py-2.5">
                <Button variant="ghost" icon={ArrowLeft} aria-label="Previous question" onClick={() => go(index-1)} disabled={saving || index===0} />
                <span className="text-sm font-semibold tabular">Question {index+1} of {visible.length}</span>
                <Button variant="ghost" icon={ArrowRight} aria-label="Next question" onClick={() => go(index+1)} disabled={saving || index===visible.length-1} />
              </div>
              <div className="space-y-4 p-4 sm:p-6">
                <div className="flex flex-wrap items-center gap-2">
                  <Pill tone={group(q)==='held'?'danger':group(q)==='approved'?'success':'brand'}>{labels[group(q)]}</Pill>
                  <Pill>{display(q.use)}</Pill><Pill>{display(q.difficulty)}</Pill>
                  {!offline && <Pill tone={q.in_use ? 'success' : 'neutral'}>{q.in_use ? 'In use' : 'Outside tests'}</Pill>}
                </div>
                <p className="text-sm font-medium text-brand-700 dark:text-brand-300">{q.concept_id} · {q.concept_name}</p>
                {waitingForAI && <p role="status">Checking the skill with Gemini…</p>}
                {suggestion === null && <Alert>Gemini is unavailable. Check the bank label or edit it manually.</Alert>}
                {proposed.bloom_level && <div className="space-y-1 text-sm text-muted">
                  <p>{proposed.learning_objective}</p>
                  <p>Bloom’s level · {display(proposed.bloom_level)} · {q.benchmark_seconds}s</p>
                  <p>{proposed.bloom_source === 'teacher' ? 'Confirmed skill' : proposed.bloom_source === 'gemini' ? 'Gemini suggestion · Verify before approving' : 'Check this suggestion before approving'} · {q.shared ? 'Shared bank' : 'School bank'}</p>
                  {!!q.prerequisite_ids?.length && <p>Builds on {q.prerequisite_ids.join(', ')}</p>}
                  {!!q.review_flags?.length && <p className="font-medium text-[var(--status-serious)]">{q.review_flags.join(' · ')}</p>}
                </div>}
                <h2 className="whitespace-pre-line text-lg font-semibold leading-relaxed [overflow-wrap:anywhere]">{q.prompt}</h2>
                <p className="text-sm text-muted">Choose your answer to reveal the saved key.</p>
                <div className="grid gap-2">
                  {q.options.map(o => <button type="button" key={o.id} disabled={saving || !!pick} aria-pressed={o.id === pick} onClick={() => { setPick(o.id); setError('') }}
                    className={`flex w-full items-start gap-3 rounded-xl border p-3 text-left text-[15px] [overflow-wrap:anywhere] ${pick && o.is_correct ? 'border-emerald-500 bg-emerald-500/10' : pick===o.id ? 'border-amber-500 bg-amber-500/10' : 'border-line-strong hover:enabled:border-brand-500'}`}>
                    <span className="grid size-7 shrink-0 place-items-center rounded-lg bg-surface-3 text-sm font-bold">{o.key}</span>
                    <span className="min-w-0 pt-0.5">{o.text}
                      {pick && <span className="mt-1 block text-xs leading-relaxed text-muted">{[o.is_correct ? 'Saved answer' : o.rationale, !o.is_correct && o.error_category ? display(o.error_category.toLowerCase()) : '', pick === o.id ? 'Your choice' : ''].filter(Boolean).join(' · ')}</span>}
                    </span>
                  </button>)}
                  {!pick && <Button variant="ghost" disabled={saving} onClick={() => { setPick('unclear'); setError('') }}>No single clear answer</Button>}
                </div>
                {pick && <div className="space-y-2 rounded-xl bg-surface-2 p-4 text-sm leading-relaxed">
                  <h3 className="flex items-center gap-2 font-semibold"><BookOpen className="size-4" />Saved solution</h3>
                  {q.solution_steps.length ? <ol className="list-decimal space-y-1 pl-5">{q.solution_steps.map((s,i) => <li key={i}>{s}</li>)}</ol> : <p>No solution steps supplied.</p>}
                </div>}
                <p className="text-xs text-muted">{q.id} · {q.source === 'ai' ? 'AI' : display(q.source)}{q.use === 'test' && ' · '+display(q.category)}</p>
              </div>
            </Card>
            <Card className="space-y-4 p-4 sm:p-5">
              <h2 className="text-lg font-semibold">Teacher review</h2>
              {pick ? <div role="status" className={`rounded-xl p-3 text-sm font-medium ${match?'bg-emerald-500/10 text-emerald-800 dark:text-emerald-300':'bg-amber-500/10 text-amber-900 dark:text-amber-200'}`}>
                {match ? 'Your answer matches the key.' : 'The answer needs a second look. Hold this question back or try again.'}
                <button type="button" disabled={saving} className="mt-2 block underline underline-offset-2" onClick={() => { setPick(''); setError('') }}>Clear my choice</button>
              </div> : <p className="text-sm leading-relaxed text-muted">Solve first. Check that exactly one option is correct, the explanation works and the level suits the class.</p>}
              {q.validation_issue && <Alert tone="error">{q.validation_issue} Edit before approving.</Alert>}
              {q.reviewed_by && <div className="space-y-1 border-l-2 border-line-strong pl-3 text-xs leading-relaxed text-muted [overflow-wrap:anywhere]">
                <p className="font-semibold">{q.reviewed_by}{q.checked_at ? ' · '+new Date(q.checked_at).toLocaleDateString('en-IN') : ''}</p>
                {q.review_notes && <p>{q.review_notes}</p>}
              </div>}
              <Textarea label="Review note" value={notes} disabled={saving} onChange={e => { setNotes(e.target.value); setError('') }} maxLength={1000} className="min-h-24" placeholder="What should change? Include a correction if needed." />
              {error && <Alert tone="error">{error}</Alert>}
              <div className="grid gap-2">
                <Button icon={Check} size="lg" disabled={!match || waitingForAI || saving || !!q.validation_issue} onClick={() => decide('verified')}>Approve</Button>
                <Button icon={Flag} variant="secondary" disabled={saving} onClick={() => decide('needs_revision')}>Hold back</Button>
                {edit && <Button icon={Pencil} variant="soft" disabled={saving} onClick={() => { if (leave()) { resetQuestion(q.id); edit(proposed) } }}>Edit and approve</Button>}
                <Button icon={ChevronRight} variant="ghost" disabled={saving || index===visible.length-1} onClick={() => go(index+1)}>Skip</Button>
              </div>
              <p className="text-xs leading-relaxed text-muted">{saving ? 'Saving decision…' : offline ? 'This copy is for teachers. Export your decisions before sharing them with your team.' : 'Holding a bank question removes it from future bank selections. Tests already issued keep their questions.'}</p>
            </Card>
          </div>}
        </div>
      </>}
    </div>
  )
}
