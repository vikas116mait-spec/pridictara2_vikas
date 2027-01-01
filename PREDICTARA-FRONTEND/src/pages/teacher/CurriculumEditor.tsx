import clsx from 'clsx'
import { ArrowLeft, ArrowRight, Check, CircleCheck, FilePlus2, Flag, ListChecks, Pencil, Plus, Sparkles, Trash2, X } from 'lucide-react'
import { useEffect, useMemo, useRef, useState } from 'react'
import { Alert, Button, Card, CardHeader, Input, Modal, ModalActions, Pill, Select, Spinner, StatusBadge, Textarea } from '../../components/ui'
import { del, post, put } from '../../lib/api'
import { useApi } from '../../lib/hooks'
import type { Chapter } from '../../lib/types'

export interface ConceptRef { id: string; name: string; description: string; status: string }

interface BankOption { id: string; key: string; text: string; is_correct: boolean; error_category?: string | null; error_code?: string | null; rationale?: string | null }
export interface BankQuestion {
  id: string; concept_id: string; title: string; prompt: string; difficulty: string; category: string
  options: BankOption[]; solution_steps: string[]
  original_id?: string | null; shared?: boolean
  benchmark_seconds?: number; bloom_level?: string; bloom_source?: string
  learning_objective?: string; review_flags?: string[]; prerequisite_ids?: string[]
  status: 'verified' | 'draft' | 'needs_revision'; source: 'ai' | 'sample' | 'teacher' | 'seed'; use: 'test' | 'practice'; in_use: boolean; review_notes: string
}
interface Coverage {
  ai_available: boolean; review_required: boolean; min_real_questions: number; usable_test_questions: number; uses_placeholders: boolean
  concepts: (ConceptRef & { questions: { test: number; practice: number; draft: number; needs_revision: number } })[]
}

const msg = (e: unknown, fallback: string) => (e instanceof Error ? e.message : fallback)
const CATEGORIES = [
  ['factual_recall', 'Factual recall'],
  ['judgement', 'Evaluating a claim'],
  ['basic_understanding', 'Basic understanding'],
  ['concept_application', 'Applying the concept'],
  ['conceptual_reasoning', 'Reasoning'],
  ['higher_order_thinking', 'Higher-order thinking'],
] as const
const MISTAKES = [
  ['', 'Not specified'],
  ['CALCULATION_ARITHMETIC', 'Calculation slip'],
  ['FORMULA_CONFUSION', 'Wrong rule or formula'],
  ['PREREQUISITE_CONCEPT_GAP', 'Missing earlier concept'],
  ['MISCONCEPTION_REPRESENTATION', 'Misconception'],
  ['IMPULSIVE_GUESS', 'Guess'],
] as const
const Q_STATUS = {
  verified: { status: 'good', label: 'Approved' },
  draft: { status: 'neutral', label: 'Draft' },
  needs_revision: { status: 'serious', label: 'Held back' },
} as const

function FormError({ error }: { error: string | null }) {
  return error ? <Alert tone="error">{error}</Alert> : null
}

function Actions({ onCancel, saving, label = 'Save', danger }: { onCancel: () => void; saving: boolean; label?: string; danger?: boolean }) {
  return (
    <ModalActions className="mt-2">
      <Button type="button" variant="secondary" onClick={onCancel}>Cancel</Button>
      <Button type="submit" variant={danger ? 'danger' : 'primary'} loading={saving}>{label}</Button>
    </ModalActions>
  )
}

/** Runs a save, keeps the dialog open with the server's message when it fails. */
function useSave(onDone: () => void) {
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState<string | null>(null)
  async function run(fn: () => Promise<unknown>) {
    setSaving(true)
    setError(null)
    try {
      await fn()
      onDone()
    } catch (e) {
      setError(msg(e, 'Could not save'))
    } finally {
      setSaving(false)
    }
  }
  return { saving, error, run }
}

// -------------------------------------------------------------
// Chapters
// -------------------------------------------------------------
export function ChapterTools({ grade, subject, chapter, nextNumber, onChanged }: {
  grade: number; subject: string; chapter: Chapter | null; nextNumber: number; onChanged: (selectId?: string | null) => void
}) {
  const [dialog, setDialog] = useState<'new' | 'rename' | 'delete' | null>(null)
  return (
    <div className="flex flex-wrap gap-2">
      <Button size="sm" variant="secondary" icon={Plus} onClick={() => setDialog('new')}>New chapter</Button>
      {chapter && <Button size="sm" variant="ghost" icon={Pencil} onClick={() => setDialog('rename')}>Rename</Button>}
      {chapter && <Button size="sm" variant="ghost" icon={Trash2} onClick={() => setDialog('delete')}>Delete</Button>}
      {dialog === 'new' && <NewChapter grade={grade} subject={subject} nextNumber={nextNumber} onClose={() => setDialog(null)} onSaved={(id) => { setDialog(null); onChanged(id) }} />}
      {dialog === 'rename' && chapter && <RenameChapter chapter={chapter} onClose={() => setDialog(null)} onSaved={() => { setDialog(null); onChanged(chapter.id) }} />}
      {dialog === 'delete' && chapter && <DeleteChapter chapter={chapter} onClose={() => setDialog(null)} onSaved={() => { setDialog(null); onChanged(null) }} />}
    </div>
  )
}

function NewChapter({ grade, subject, nextNumber, onClose, onSaved }: { grade: number; subject: string; nextNumber: number; onClose: () => void; onSaved: (id: string) => void }) {
  const [name, setName] = useState('')
  const [number, setNumber] = useState(nextNumber)
  const [prefix, setPrefix] = useState('')
  const [domain, setDomain] = useState('')
  const created = useRef('')
  const { saving, error, run } = useSave(() => onSaved(created.current))
  const suggested = `G${grade}${name.replace(/[^A-Za-z]/g, '').slice(0, 3).toUpperCase()}`
  return (
    <Modal open onClose={onClose} title={`New chapter — Grade ${grade} ${subject}`}>
      <form className="space-y-3" onSubmit={(e) => {
        e.preventDefault()
        run(async () => {
          const r = await post<{ chapter: { id: string } }>('/curriculum/chapter/create', {
            name, number, prefix: prefix || suggested, domain: domain || 'General', class_level: grade, subject,
          })
          created.current = r.chapter.id
        })
      }}>
        <Input label="Chapter name" value={name} onChange={(e) => setName(e.target.value)} required maxLength={200} autoFocus />
        <div className="grid grid-cols-2 gap-3">
          <Input label="Chapter number" type="number" min={1} max={99} value={number} onChange={(e) => setNumber(Number(e.target.value))} required />
          <Input label="Short code" value={prefix} onChange={(e) => setPrefix(e.target.value.replace(/[^A-Za-z0-9]/g, '').toUpperCase())} placeholder={suggested} maxLength={12} hint="Used in concept ids, e.g. FRC-01" />
        </div>
        <Input label="Strand (optional)" value={domain} onChange={(e) => setDomain(e.target.value)} placeholder="e.g. Number, Geometry, Life science" maxLength={100} />
        <FormError error={error} />
        <Actions onCancel={onClose} saving={saving} label="Create chapter" />
      </form>
    </Modal>
  )
}

function RenameChapter({ chapter, onClose, onSaved }: { chapter: Chapter; onClose: () => void; onSaved: () => void }) {
  const [name, setName] = useState(chapter.name)
  const [number, setNumber] = useState(chapter.number)
  const { saving, error, run } = useSave(onSaved)
  return (
    <Modal open onClose={onClose} title="Edit chapter">
      <form className="space-y-3" onSubmit={(e) => { e.preventDefault(); run(() => put(`/curriculum/chapter/${chapter.id}`, { name, number })) }}>
        <Input label="Chapter name" value={name} onChange={(e) => setName(e.target.value)} required maxLength={200} autoFocus />
        <Input label="Chapter number" type="number" min={1} max={99} value={number} onChange={(e) => setNumber(Number(e.target.value))} required />
        <FormError error={error} />
        <Actions onCancel={onClose} saving={saving} />
      </form>
    </Modal>
  )
}

function DeleteChapter({ chapter, onClose, onSaved }: { chapter: Chapter; onClose: () => void; onSaved: () => void }) {
  const { saving, error, run } = useSave(onSaved)
  return (
    <Modal open onClose={onClose} title="Delete this chapter?">
      <form className="space-y-3" onSubmit={(e) => { e.preventDefault(); run(() => del(`/curriculum/chapter/${chapter.id}`)) }}>
        <p className="text-sm">“{chapter.name}” will be removed together with its concepts, links and questions. This cannot be undone.</p>
        <p className="text-sm text-muted">A chapter that students have already been tested on cannot be deleted.</p>
        <FormError error={error} />
        <Actions onCancel={onClose} saving={saving} label="Delete chapter" danger />
      </form>
    </Modal>
  )
}

// -------------------------------------------------------------
// Concepts and links
// -------------------------------------------------------------
export function ConceptDialog({ chapterId, concept, others, onClose, onSaved }: {
  chapterId: string; concept: ConceptRef | null; others: ConceptRef[]; onClose: () => void; onSaved: (id?: string) => void
}) {
  const [name, setName] = useState(concept?.name ?? '')
  const [description, setDescription] = useState(concept?.description ?? '')
  const [prereqs, setPrereqs] = useState<string[]>([])
  const saved = useRef<string | undefined>(concept?.id)
  const { saving, error, run } = useSave(() => onSaved(saved.current))
  return (
    <Modal open onClose={onClose} title={concept ? `Edit ${concept.id}` : 'New concept'}>
      <form className="space-y-3" onSubmit={(e) => {
        e.preventDefault()
        run(async () => {
          if (concept) await put(`/knowledge-graph/record/${concept.id}`, { name, description, status: 'verified' })
          else saved.current = (await post<{ concept: { id: string } }>('/knowledge-graph/concept/create', { chapter_id: chapterId, name, description, prerequisites: prereqs })).concept.id
        })
      }}>
        <Input label="Concept name" value={name} onChange={(e) => setName(e.target.value)} required maxLength={200} autoFocus />
        <Textarea label="What should a student be able to do?" value={description} onChange={(e) => setDescription(e.target.value)} maxLength={1000} />
        {!concept && others.length > 0 && (
          <fieldset>
            <legend className="mb-1 text-sm font-medium">Builds on (optional)</legend>
            <div className="max-h-36 space-y-1 overflow-auto rounded-xl border border-line-strong p-2">
              {others.map((o) => (
                <label key={o.id} className="flex items-center gap-2 text-sm">
                  <input type="checkbox" checked={prereqs.includes(o.id)} onChange={(e) => setPrereqs(e.target.checked ? [...prereqs, o.id] : prereqs.filter((p) => p !== o.id))} />
                  <span className="font-mono text-xs text-muted">{o.id}</span> {o.name}
                </label>
              ))}
            </div>
          </fieldset>
        )}
        {concept && <p className="text-xs text-muted">Saving marks this concept as verified by you.</p>}
        <FormError error={error} />
        <Actions onCancel={onClose} saving={saving} label={concept ? 'Save' : 'Add concept'} />
      </form>
    </Modal>
  )
}

export function DeleteConceptDialog({ concept, onClose, onSaved }: { concept: ConceptRef; onClose: () => void; onSaved: () => void }) {
  const { saving, error, run } = useSave(onSaved)
  return (
    <Modal open onClose={onClose} title="Delete this concept?">
      <form className="space-y-3" onSubmit={(e) => { e.preventDefault(); run(() => del(`/knowledge-graph/record/${encodeURIComponent(concept.id)}`)) }}>
        <p className="text-sm">“{concept.name}” ({concept.id}) will be removed with its links and its questions. Past student reports keep their results.</p>
        <FormError error={error} />
        <Actions onCancel={onClose} saving={saving} label="Delete concept" danger />
      </form>
    </Modal>
  )
}

/** Adds a "builds on" link from another concept of the chapter to the focused one. */
export function AddLink({ target, candidates, onChanged }: { target: string; candidates: ConceptRef[]; onChanged: () => void }) {
  const [source, setSource] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  useEffect(() => { setSource(''); setError(null) }, [target])
  if (!candidates.length) return null
  async function add() {
    setBusy(true)
    setError(null)
    try {
      await post('/knowledge-graph/edge/create', { source_id: source, target_id: target })
      setSource('')
      onChanged()
    } catch (e) {
      setError(msg(e, 'Could not add the link'))
    } finally {
      setBusy(false)
    }
  }
  return (
    <div className="mt-2">
      <div className="flex items-end gap-2">
        <div className="flex-1">
          <Select aria-label="Concept this builds on" value={source} onChange={(e) => setSource(e.target.value)}>
            <option value="">Add a concept this builds on…</option>
            {candidates.map((c) => <option key={c.id} value={c.id}>{c.id} · {c.name}</option>)}
          </Select>
        </div>
        <Button size="sm" variant="secondary" disabled={!source} loading={busy} onClick={add}>Add</Button>
      </div>
      {error && <p role="alert" className="mt-1 text-xs text-red-600 dark:text-red-300">{error}</p>}
    </div>
  )
}

export async function removeLink(edgeId: string) {
  await del(`/knowledge-graph/record/${encodeURIComponent(edgeId)}`)
}

// -------------------------------------------------------------
// Chapter content status + AI drafting
// -------------------------------------------------------------
export function ChapterContent({ chapterId, version, onChanged }: { chapterId: string; version: number; onChanged: () => void }) {
  const cov = useApi<Coverage>(`/knowledge-graph/chapter/${chapterId}/coverage`)
  const [busy, setBusy] = useState<string | null>(null)
  const [note, setNote] = useState<{ tone: 'success' | 'error' | 'warning'; text: string } | null>(null)
  const stop = useRef(false)
  const [reviewing, setReviewing] = useState(false)
  const reload = cov.reload
  useEffect(() => { if (version) reload() }, [version, reload])
  useEffect(() => { setNote(null); return () => { stop.current = true } }, [chapterId])

  const c = cov.data
  if (!c) return cov.error ? <Alert tone="error">{cov.error.message}</Alert> : null
  const empty = c.concepts.filter((x) => x.questions.test + x.questions.draft + x.questions.needs_revision < 2)
  const waiting = c.concepts.reduce((n, x) => n + x.questions.needs_revision + (c.review_required ? x.questions.draft : 0), 0)

  async function draftConcepts() {
    setBusy('Drafting concepts…')
    setNote(null)
    try {
      const r = await post<{ message: string }>(`/knowledge-graph/chapter/${chapterId}/ai/concepts`, {})
      setNote({ tone: 'success', text: `${r.message} Check the names and descriptions, then draft questions for them.` })
    } catch (e) {
      setNote({ tone: 'error', text: msg(e, 'Could not draft concepts') })
    }
    setBusy(null)
    cov.reload()
    onChanged()
  }

  const drafts = c.concepts.reduce((n, x) => n + x.questions.draft, 0)
  async function approveAll() {
    if (!window.confirm(`Approve only drafts with previously confirmed skills? Other questions stay in review.`)) return
    setBusy('Approving…')
    setNote(null)
    try {
      const r = await post<{ message: string }>(`/knowledge-graph/chapter/${chapterId}/questions/approve-drafts`)
      setNote({ tone: 'success', text: r.message })
    } catch (e) {
      setNote({ tone: 'error', text: msg(e, 'Could not approve') })
    }
    setBusy(null)
    cov.reload()
    onChanged()
  }

  async function draftAllQuestions() {
    stop.current = false
    setNote(null)
    let added = 0
    let dropped = 0
    let failed: string | null = null
    for (const [i, concept] of empty.entries()) {
      if (stop.current) break
      setBusy(`Writing questions for “${concept.name}” (${i + 1} of ${empty.length})…`)
      try {
        const r = await post<{ questions: unknown[]; stats: { rejected_by_check: number } }>(`/knowledge-graph/concept/${encodeURIComponent(concept.id)}/ai/questions`, {})
        added += r.questions.length
        dropped += r.stats.rejected_by_check
      } catch (e) {
        failed = msg(e, 'AI drafting stopped')
        break
      }
    }
    setBusy(null)
    const summary = `${added} question${added === 1 ? '' : 's'} added${dropped ? `, ${dropped} discarded by the answer check` : ''}.`
    setNote(failed ? { tone: added ? 'warning' : 'error', text: `${added ? summary + ' Then it stopped: ' : ''}${failed}` } : { tone: 'success', text: summary })
    cov.reload()
    onChanged()
  }

  return (
    <Card className="mb-6 p-5">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div className="min-w-0 flex-1">
          <p className="flex items-center gap-2 font-semibold">
            {c.uses_placeholders ? <Flag className="size-4 text-[var(--status-serious)]" /> : <CircleCheck className="size-4 text-[var(--status-good)]" />}
            {c.uses_placeholders ? 'Not enough approved questions for a test yet' : 'Ready: tests on this chapter use real questions'}
          </p>
          <p className="mt-1 text-sm text-muted">
            {c.usable_test_questions} real test question{c.usable_test_questions === 1 ? '' : 's'} across {c.concepts.length} concept{c.concepts.length === 1 ? '' : 's'}.
            {c.uses_placeholders && ` Students can take a test on this chapter once it has ${c.min_real_questions} approved questions (aim for at least 2 per concept). Only real questions are ever used; when AI is on it can write some for each test.`}
            {waiting > 0 && ` ${waiting} question${waiting === 1 ? ' is' : 's are'} waiting for your review and not used yet.`}
          </p>
        </div>
        {drafts > 0 && (
          <div className="flex flex-wrap gap-2">
            <Button size="sm" icon={ListChecks} disabled={!!busy} onClick={() => setReviewing(true)}>Review {drafts} draft{drafts === 1 ? '' : 's'} one by one</Button>
            <Button size="sm" variant="secondary" icon={Check} disabled={!!busy} onClick={approveAll}>Approve confirmed</Button>
          </div>
        )}
        {c.ai_available ? (
          <div className="flex flex-wrap gap-2">
            {c.concepts.length < 4 && <Button size="sm" variant="secondary" icon={Sparkles} disabled={!!busy} onClick={draftConcepts}>Draft concepts with AI</Button>}
            {empty.length > 0 && <Button size="sm" icon={Sparkles} disabled={!!busy} onClick={draftAllQuestions}>Draft questions for {empty.length} concept{empty.length === 1 ? '' : 's'}</Button>}
          </div>
        ) : <Pill>AI drafting is off (no Gemini key)</Pill>}
      </div>
      {busy && (
        <div className="mt-3 flex items-center justify-between gap-3 rounded-xl bg-surface-2 px-3 py-2 text-sm" role="status">
          <span className="flex items-center gap-2"><Spinner label="" />{busy}</span>
          {busy.startsWith('Writing') && <button className="text-xs font-medium hover:underline" onClick={() => { stop.current = true }}>Stop after this one</button>}
        </div>
      )}
      {note && <div className="mt-3"><Alert tone={note.tone}>{note.text}</Alert></div>}
      {reviewing && <DraftReview chapterId={chapterId} concepts={c.concepts} onClose={() => { setReviewing(false); cov.reload(); onChanged() }} />}
      {c.ai_available && (empty.length > 0 || c.concepts.length < 4) && !busy && (
        <p className="mt-3 text-xs text-muted">
          AI drafts are checked by a second AI pass that solves each question without seeing the answer; mismatches are thrown away.
          {c.review_required ? ' They are used only after you approve them.' : ' They are used in tests straight away — hold back any you disagree with.'}
          {' '}Each concept takes about half a minute and two calls from the daily AI allowance.
        </p>
      )}
    </Card>
  )
}

// -------------------------------------------------------------
// Review a chapter's draft questions one at a time
// -------------------------------------------------------------
type Decision = 'approved' | 'held' | 'skipped'

function DraftReview({ chapterId, concepts, onClose }: { chapterId: string; concepts: ConceptRef[]; onClose: () => void }) {
  const list = useApi<BankQuestion[]>(`/knowledge-graph/questions?chapter_id=${encodeURIComponent(chapterId)}`)
  // The list is loaded once and not reloaded while reviewing, so the queue stays put as questions are approved.
  const queue = useMemo(() => (list.data ? list.data.filter((q) => q.status === 'draft') : null), [list.data])
  const [i, setI] = useState(0)
  const [decisions, setDecisions] = useState<Record<string, Decision>>({})
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [editing, setEditing] = useState(false)

  const q = queue?.[i]
  const total = queue?.length ?? 0
  const finished = queue !== null && i >= total
  const conceptOf = (id: string) => concepts.find((c) => c.id === id)

  async function decide(d: Decision) {
    if (!q || busy) return
    setError(null)
    if (d !== 'skipped') {
      setBusy(true)
      try {
        await post(`/knowledge-graph/question/${q.id}/status`, d === 'approved' ? { status: 'verified', bloom_level: q.bloom_level, learning_objective: q.learning_objective } : { status: 'needs_revision', notes: 'Held back by a teacher during review.' })
      } catch (e) {
        setError(msg(e, 'Could not save'))
        setBusy(false)
        return
      }
      setBusy(false)
    }
    setDecisions((prev) => ({ ...prev, [q.id]: d }))
    setI((n) => n + 1)
  }

  // Keyboard: A approve, H hold back, S or → skip, ← back. Ignored while editing or typing.
  useEffect(() => {
    const h = (e: KeyboardEvent) => {
      if (editing || e.ctrlKey || e.metaKey || e.altKey || (e.target as HTMLElement)?.closest('input,textarea,select')) return
      const k = e.key.toLowerCase()
      if (k === 'a') decide('approved')
      else if (k === 'h') decide('held')
      else if (k === 's' || k === 'arrowright') decide('skipped')
      else if (k === 'arrowleft') setI((n) => Math.max(0, n - 1))
      else return
      e.preventDefault()
    }
    window.addEventListener('keydown', h)
    return () => window.removeEventListener('keydown', h)
  })

  const counts = Object.values(decisions).reduce((acc, d) => ({ ...acc, [d]: (acc[d] ?? 0) + 1 }), {} as Record<Decision, number>)
  const concept = q ? conceptOf(q.concept_id) : undefined

  return (
    <div className="fixed inset-0 z-50 grid place-items-center bg-black/40 p-4 backdrop-blur-sm" role="dialog" aria-modal aria-label="Review draft questions">
      <Card className="flex max-h-[90vh] w-full max-w-2xl flex-col animate-pop">
        <div className="flex items-center justify-between gap-3 border-b border-line px-6 py-4">
          <div>
            <h2 className="text-lg font-semibold">Review draft questions</h2>
            <p className="text-xs text-muted">{queue === null ? 'Loading…' : finished ? 'All done' : `${i + 1} of ${total}`}</p>
          </div>
          <Button size="sm" variant="ghost" icon={X} onClick={onClose} aria-label="Close review" />
        </div>
        {queue !== null && total > 0 && <div className="h-1 bg-surface-3"><div className="h-1 bg-brand-500 transition-all" style={{ width: `${Math.min(100, (i / total) * 100)}%` }} /></div>}

        <div className="min-h-0 flex-1 overflow-y-auto px-6 py-5">
          {list.loading && !list.data ? <Spinner /> : list.error ? <Alert tone="error">{list.error.message}</Alert> : total === 0 ? (
            <p className="py-8 text-center text-sm text-muted">No draft questions in this chapter.</p>
          ) : finished ? (
            <div className="py-6 text-center">
              <CircleCheck className="mx-auto size-10 text-[var(--status-good)]" />
              <p className="mt-3 text-lg font-semibold">Review finished</p>
              <p className="mt-1 text-sm text-muted">{counts.approved ?? 0} approved · {counts.held ?? 0} held back · {counts.skipped ?? 0} skipped (still drafts)</p>
            </div>
          ) : q && (
            <div>
              <div className="mb-3 flex flex-wrap items-center gap-1.5">
                <Pill>{concept?.name ?? q.concept_id}</Pill>
                <Pill>{q.use === 'practice' ? 'Practice' : 'Test'}</Pill>
                <Pill>{q.difficulty}</Pill>
                {decisions[q.id] && <Pill>Already {decisions[q.id] === 'held' ? 'held back' : decisions[q.id]}</Pill>}
              </div>
              <p className="text-base font-medium leading-relaxed">{q.prompt}</p>
              <ul className="mt-4 space-y-2">
                {q.options.map((o) => (
                  <li key={o.id} className={clsx('rounded-xl border p-3 text-sm', o.is_correct ? 'border-emerald-500/50 bg-emerald-50/70 dark:bg-emerald-500/10' : 'border-line')}>
                    <p className="flex items-start gap-2">
                      {o.is_correct ? <Check className="mt-0.5 size-4 shrink-0 text-[var(--status-good)]" aria-label="Correct answer" /> : <X className="mt-0.5 size-4 shrink-0 text-muted" aria-label="Wrong answer" />}
                      <span className={clsx(o.is_correct && 'font-medium')}>{o.text}</span>
                    </p>
                    {o.rationale && <p className="mt-1 pl-6 text-xs text-muted">{o.rationale}</p>}
                  </li>
                ))}
              </ul>
              {q.solution_steps.length > 0 && (
                <div className="mt-4 rounded-xl bg-surface-2 p-3 text-sm">
                  <p className="text-xs font-semibold uppercase tracking-wider text-muted">Solution</p>
                  <ol className="mt-1 list-decimal space-y-0.5 pl-5">{q.solution_steps.map((st, j) => <li key={j}>{st}</li>)}</ol>
                </div>
              )}
              <p className="mt-4 text-xs text-muted">Check that exactly one answer is right and the question makes sense to a student.</p>
            </div>
          )}
          {error && <div className="mt-3"><Alert tone="error">{error}</Alert></div>}
        </div>

        <div className="flex flex-wrap items-center justify-between gap-2 border-t border-line px-6 py-4">
          {finished || total === 0 ? (
            <><span />{<Button onClick={onClose}>Close</Button>}</>
          ) : q ? (
            <>
              <div className="flex gap-1">
                <Button size="sm" variant="ghost" icon={ArrowLeft} disabled={i === 0 || busy} onClick={() => setI(i - 1)} aria-label="Previous question" />
                <Button size="sm" variant="ghost" icon={Pencil} disabled={busy || !concept} onClick={() => setEditing(true)}>Edit</Button>
              </div>
              <div className="flex flex-wrap gap-2">
                <Button size="sm" variant="ghost" disabled={busy} onClick={() => decide('skipped')}>Skip <ArrowRight className="size-3.5" /> <kbd className="ml-1 text-[10px] opacity-60">S</kbd></Button>
                <Button size="sm" variant="secondary" icon={Flag} disabled={busy} onClick={() => decide('held')}>Hold back <kbd className="ml-1 text-[10px] opacity-60">H</kbd></Button>
                <Button size="sm" icon={Check} loading={busy} onClick={() => decide('approved')}>Approve <kbd className="ml-1 text-[10px] opacity-70">A</kbd></Button>
              </div>
            </>
          ) : null}
        </div>
      </Card>
      {editing && q && concept && (
        <QuestionDialog concept={concept} chapterId={chapterId} question={q} onClose={() => setEditing(false)}
          onSaved={() => { setEditing(false); setDecisions((prev) => ({ ...prev, [q.id]: 'approved' })); setI((n) => n + 1) }} />
      )}
    </div>
  )
}

// -------------------------------------------------------------
// Question bank for one concept
// -------------------------------------------------------------
export function QuestionBank({ concept, chapterId, aiVersion, onChanged }: { concept: ConceptRef; chapterId: string; aiVersion: number; onChanged: () => void }) {
  const list = useApi<BankQuestion[]>(`/knowledge-graph/questions?concept_id=${encodeURIComponent(concept.id)}`)
  const [editing, setEditing] = useState<BankQuestion | 'new' | null>(null)
  const [open, setOpen] = useState<string | null>(null)
  const [busy, setBusy] = useState<string | null>(null)
  const [note, setNote] = useState<{ tone: 'success' | 'error'; text: string } | null>(null)
  const reload = list.reload
  useEffect(() => { if (aiVersion) reload() }, [aiVersion, reload])
  useEffect(() => { setNote(null); setOpen(null) }, [concept.id])

  function changed() {
    list.reload()
    onChanged()
  }
  async function act(id: string, fn: () => Promise<unknown>) {
    setBusy(id)
    setNote(null)
    try {
      await fn()
    } catch (e) {
      setNote({ tone: 'error', text: msg(e, 'Could not save') })
    }
    setBusy(null)
    changed()
  }
  async function draft() {
    setBusy('ai')
    setNote(null)
    try {
      const r = await post<{ message: string }>(`/knowledge-graph/concept/${encodeURIComponent(concept.id)}/ai/questions`, {})
      setNote({ tone: 'success', text: r.message })
    } catch (e) {
      setNote({ tone: 'error', text: msg(e, 'Could not draft questions') })
    }
    setBusy(null)
    changed()
  }

  const questions = list.data ?? []
  return (
    <Card className="xl:col-span-2">
      <CardHeader
        icon={FilePlus2}
        title={`Questions for ${concept.name}`}
        subtitle={`${questions.filter((q) => q.use === 'test' && q.in_use).length} in tests · ${questions.filter((q) => q.use === 'practice' && q.in_use).length} in practice`}
        action={
          <div className="flex gap-2">
            <Button size="sm" variant="secondary" icon={Sparkles} loading={busy === 'ai'} disabled={!!busy} onClick={draft}>Draft with AI</Button>
            <Button size="sm" icon={Plus} onClick={() => setEditing('new')}>Write one</Button>
          </div>
        }
      />
      <div className="p-4">
        {note && <div className="mb-3"><Alert tone={note.tone}>{note.text}</Alert></div>}
        {busy === 'ai' && <p className="mb-3 text-sm text-muted" role="status">Writing and double-checking questions — about half a minute…</p>}
        {list.loading && !list.data ? <Spinner /> : list.error ? <Alert tone="error">{list.error.message}</Alert> : questions.length === 0 ? (
          <p className="py-6 text-center text-sm text-muted">No real questions yet. This concept is left out of tests until it has some.</p>
        ) : (
          <ul className="space-y-2">
            {questions.map((q) => {
              const st = Q_STATUS[q.status] ?? Q_STATUS.draft
              const isOpen = open === q.id
              return (
                <li key={q.id} className={clsx('rounded-xl border border-line', !q.in_use && 'opacity-70')}>
                  <button className="flex w-full items-start justify-between gap-3 px-3 py-2.5 text-left" onClick={() => setOpen(isOpen ? null : q.id)} aria-expanded={isOpen}>
                    <span className="min-w-0 text-sm">{q.prompt}</span>
                    <span className="flex shrink-0 flex-wrap items-center justify-end gap-1.5">
                      <Pill>{q.use === 'practice' ? 'Practice' : 'Test'}</Pill>
                      <Pill>{q.difficulty}</Pill>
                      <StatusBadge {...st} />
                    </span>
                  </button>
                  {isOpen && (
                    <div className="border-t border-line px-3 py-3">
                      <ul className="space-y-1.5">
                        {q.options.map((o) => (
                          <li key={o.id} className="flex items-start gap-2 text-sm">
                            {o.is_correct ? <Check className="mt-0.5 size-4 shrink-0 text-[var(--status-good)]" aria-label="Correct answer" /> : <X className="mt-0.5 size-4 shrink-0 text-muted" aria-label="Wrong answer" />}
                            <span><span className={clsx(o.is_correct && 'font-medium')}>{o.text}</span>{o.rationale && <span className="block text-xs text-muted">{o.rationale}</span>}</span>
                          </li>
                        ))}
                      </ul>
                      {q.solution_steps.length > 0 && <p className="mt-3 text-xs text-muted"><span className="font-medium">Solution:</span> {q.solution_steps.join(' → ')}</p>}
                      {q.review_notes && <p className="mt-2 text-xs text-muted">{q.review_notes}</p>}
                      <div className="mt-3 flex flex-wrap gap-2">
                        {q.status !== 'verified' && <Button size="sm" variant="secondary" icon={Check} loading={busy === q.id} onClick={() => act(q.id, () => post(`/knowledge-graph/question/${q.id}/status`, { status: 'verified', bloom_level: q.bloom_level, learning_objective: q.learning_objective }))}>Approve</Button>}
                        {q.status !== 'needs_revision' && <Button size="sm" variant="ghost" icon={Flag} disabled={busy === q.id} onClick={() => act(q.id, () => post(`/knowledge-graph/question/${q.id}/status`, { status: 'needs_revision', notes: 'Held back by a teacher.' }))}>Hold back</Button>}
                        <Button size="sm" variant="ghost" icon={Pencil} onClick={() => setEditing(q)}>Edit</Button>
                        <Button size="sm" variant="ghost" icon={Trash2} disabled={busy === q.id} onClick={() => { if (window.confirm('Delete this question?')) act(q.id, () => del(`/knowledge-graph/question/${q.id}`)) }}>Delete</Button>
                      </div>
                    </div>
                  )}
                </li>
              )
            })}
          </ul>
        )}
      </div>
      {editing && <QuestionDialog key={editing === 'new' ? 'new' : editing.id} concept={concept} chapterId={chapterId} question={editing === 'new' ? null : editing} onClose={() => setEditing(null)} onSaved={() => { setEditing(null); changed() }} />}
    </Card>
  )
}

interface DraftOption { id: string; text: string; is_correct: boolean; error_category: string; rationale: string }

export function QuestionDialog({ concept, chapterId, question, onClose, onSaved }: { concept: ConceptRef; chapterId: string; question: BankQuestion | null; onClose: () => void; onSaved: () => void }) {
  const [prompt, setPrompt] = useState(question?.prompt ?? '')
  const [use, setUse] = useState<'test' | 'practice'>(question?.use ?? 'test')
  const [suggesting, setSuggesting] = useState(false)
  const [suggested, setSuggested] = useState(false)
  const [bloom, setBloom] = useState(question?.bloom_level ?? '')
  const [objective, setObjective] = useState(question?.learning_objective ?? '')
  const [seconds, setSeconds] = useState(String(question?.benchmark_seconds ?? 120))
  const [difficulty, setDifficulty] = useState(question?.difficulty ?? 'medium')
  const [category, setCategory] = useState(question && question.use === 'test' ? question.category : 'concept_application')
  const [steps, setSteps] = useState((question?.solution_steps ?? []).join('\n'))
  const [options, setOptions] = useState<DraftOption[]>(() =>
    question
      ? question.options.map((o) => ({ id: o.id, text: o.text, is_correct: o.is_correct, error_category: o.error_category ?? '', rationale: o.rationale ?? '' }))
      : ['a', 'b', 'c', 'd'].map((id, i) => ({ id, text: '', is_correct: i === 0, error_category: '', rationale: '' })),
  )
  const { saving, error, run } = useSave(onSaved)
  const [localError, setLocalError] = useState<string | null>(null)
  const setOpt = (i: number, patch: Partial<DraftOption>) => setOptions((prev) => prev.map((o, j) => (j === i ? { ...o, ...patch } : o)))

  async function suggest() {
    const choices = options.map(o => o.text.trim()).filter(Boolean)
    if (choices.length < 2 || prompt.trim().length < 3) return setLocalError('Enter a question and at least two choices first.')
    setSuggesting(true); setLocalError(null)
    try {
      const r = await post<{bloom_level: string; learning_objective: string}>('/knowledge-graph/bloom/suggest', { prompt, choices })
      setBloom(r.bloom_level); setObjective(r.learning_objective); setSuggested(true)
    } catch (e) { setLocalError(msg(e, 'Choose a level and objective manually.')) }
    finally { setSuggesting(false) }
  }

  function submit(e: React.FormEvent) {
    e.preventDefault()
    if (suggesting) return
    if (!objective.trim() || !steps.trim()) return setLocalError('Add a learning objective and a worked solution.')
    const filled = options.filter((o) => o.text.trim())
    if (filled.length < 2) return setLocalError('Give at least two answer options.')
    if (!filled.some((o) => o.is_correct)) return setLocalError('Mark which option is the correct answer.')
    if (new Set(filled.map((o) => o.text.trim().toLowerCase())).size !== filled.length) return setLocalError('Two options have the same text.')
    setLocalError(null)
    const body = {
      concept_id: concept.id,
      chapter_id: chapterId,
      title: question?.title ?? `${concept.name} — ${use === 'practice' ? 'Practice' : 'Test'} (${difficulty})`,
      prompt: prompt.trim(),
      difficulty,
      bloom_level: bloom,
      learning_objective: objective.trim(),
      benchmark_seconds: Number(seconds),
      category: use === 'practice' ? 'practice' : category,
      solution_steps: steps.split('\n').map((s) => s.trim()).filter(Boolean),
      options: filled.map((o, i) => ({
        id: o.id, key: 'ABCDEF'[i], text: o.text.trim(), is_correct: o.is_correct,
        error_category: o.is_correct || !o.error_category ? null : o.error_category,
        rationale: o.rationale.trim() || null,
      })),
    }
    run(() => (question ? put(`/knowledge-graph/question/${question.id}`, body) : post('/knowledge-graph/question/create', body)))
  }

  return (
    <Modal open onClose={onClose} title={question ? 'Edit question' : `New question — ${concept.name}`}>
      <form className="max-h-[72vh] space-y-3 overflow-auto pr-1" onSubmit={submit}>
        <Textarea label="Question" value={prompt} onChange={(e) => setPrompt(e.target.value)} required maxLength={1200} autoFocus />
        <fieldset>
          <legend className="mb-1 text-sm font-medium">Answer options <span className="font-normal text-muted">— select the correct one</span></legend>
          <div className="space-y-2">
            {options.map((o, i) => (
              <div key={o.id} className="rounded-xl border border-line-strong p-2">
                <div className="flex items-center gap-2">
                  <input type="radio" name="correct" checked={o.is_correct} onChange={() => setOptions((prev) => prev.map((x, j) => ({ ...x, is_correct: j === i })))} aria-label={`Option ${i + 1} is correct`} />
                  <div className="flex-1"><Input aria-label={`Option ${i + 1}`} value={o.text} onChange={(e) => setOpt(i, { text: e.target.value })} placeholder={`Option ${i + 1}`} maxLength={300} /></div>
                </div>
                {!o.is_correct && o.text.trim() && (
                  <div className="mt-2 grid grid-cols-1 gap-2 pl-6 sm:grid-cols-2">
                    <Select aria-label={`Mistake behind option ${i + 1}`} value={o.error_category} onChange={(e) => setOpt(i, { error_category: e.target.value })}>
                      {MISTAKES.map(([v, l]) => <option key={v} value={v}>{v ? l : 'Type of mistake…'}</option>)}
                    </Select>
                    <Input aria-label={`Note for option ${i + 1}`} value={o.rationale} onChange={(e) => setOpt(i, { rationale: e.target.value })} placeholder="Why a student picks this (optional)" maxLength={300} />
                  </div>
                )}
              </div>
            ))}
          </div>
        </fieldset>
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
          <Select label="Used in" value={use} onChange={(e) => setUse(e.target.value as 'test' | 'practice')}><option value="test">Tests</option><option value="practice">Practice</option></Select>
          <Select label="Difficulty" value={difficulty} onChange={(e) => setDifficulty(e.target.value)}>{['easy', 'medium', 'hard', 'advanced'].map((d) => <option key={d}>{d}</option>)}</Select>
          {use === 'test' && <Select label="Tests for" value={category} onChange={(e) => setCategory(e.target.value)}>{CATEGORIES.map(([v, l]) => <option key={v} value={v}>{l}</option>)}{!CATEGORIES.some(([v]) => v === category) && <option value={category}>{category.replace(/_/g, ' ')}</option>}</Select>}
        </div>
        <Button icon={Sparkles} variant="soft" size="sm" loading={suggesting} onClick={suggest}>Suggest skill and objective with Gemini</Button>
        {(suggested || question?.bloom_source === 'gemini') && <p className="text-sm text-muted">Gemini suggestion. Check the skill and objective before saving.</p>}
        <Input required label="Learning objective" maxLength={500} value={objective} onChange={e => setObjective(e.target.value)} />
        <div className="grid gap-3 sm:grid-cols-2">
          <Select required label="Primary Bloom’s level" value={bloom} onChange={e => setBloom(e.target.value)}>
            <option value="" disabled>Select a skill</option>
            {['Remember','Understand','Apply','Analyse','Evaluate'].map(name => <option key={name} value={name.toLowerCase()}>{name}</option>)}
          </Select>
          <Input required type="number" label="Expected time (seconds)" min={5} max={3600} value={seconds} onChange={e => setSeconds(e.target.value)} />
        </div>
        {question?.bloom_source === 'suggested' && <p className="text-xs text-muted">Check the suggested skill before saving. Difficulty is recorded separately.</p>}
        <Textarea required label="Solution steps (one per line)" value={steps} onChange={(e) => setSteps(e.target.value)} className="min-h-20" maxLength={1500} />
        {question && question.status !== 'verified' && <p className="text-xs text-muted">Saving approves this question.</p>}
        <FormError error={localError ?? error} />
        <Actions onCancel={onClose} saving={saving} label={question ? 'Save question' : 'Add question'} />
      </form>
    </Modal>
  )
}
