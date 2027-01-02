import clsx from 'clsx'
import { ArrowLeft, ArrowRight, Camera, CheckCheck, Gauge, Loader2, PartyPopper, Send, X } from 'lucide-react'
import { useCallback, useEffect, useRef, useState, type ReactNode } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import QuestionCard from '../components/QuestionCard'
import { Toast } from '../components/fun'
import { useMilestone } from '../lib/fun'
import { useT } from '../lib/i18n'
import { Alert, Button, Card, EmptyState, ErrorState, Modal, ModalActions, ProgressBar, Spinner } from '../components/ui'
import { api, ApiError, post } from '../lib/api'
import { compressImage } from '../lib/image'
import { useApi } from '../lib/hooks'
import type { AdaptiveView, PipelineResponse, PublicQuestion } from '../lib/types'

const MAX_SECONDS = 3600 // the server's limit per question
const MAX_PHOTOS = 10 // the AI reads at most this many rough-work photos per test
const clampSeconds = (s: number | undefined) => Math.min(s ?? 0, MAX_SECONDS)

/** Warns before the tab is closed or reloaded while there is unsaved work. */
function useLeaveWarning(active: boolean) {
  useEffect(() => {
    if (!active) return
    const warn = (e: BeforeUnloadEvent) => e.preventDefault()
    window.addEventListener('beforeunload', warn)
    return () => window.removeEventListener('beforeunload', warn)
  }, [active])
}

/** Tracks time spent on each question while it is visible (accumulates across revisits). */
function useQuestionTimer(activeId: string | null, initial: Record<string, number> = {}) {
  const [totals, setTotals] = useState<Record<string, number>>(initial)
  useEffect(() => {
    if (!activeId) return
    const t = setInterval(() => setTotals((prev) => ({ ...prev, [activeId]: (prev[activeId] ?? 0) + 1 })), 1000)
    return () => clearInterval(t)
  }, [activeId])
  return { totals, current: activeId ? totals[activeId] ?? 0 : 0 }
}

/** Back / Next: pinned to the bottom of the screen on phones, so the next step is always under the thumb. */
function TestActions({ children }: { children: ReactNode }) {
  return (
    <div className="sticky bottom-0 z-20 -mx-4 mt-6 border-t border-line bg-surface/90 px-4 pb-[max(0.75rem,env(safe-area-inset-bottom))] pt-3 backdrop-blur-xl sm:static sm:mx-0 sm:border-0 sm:bg-transparent sm:p-0 sm:backdrop-blur-none">
      <div className="flex items-center justify-between gap-3">{children}</div>
    </div>
  )
}

/** Numbered buttons to jump between questions: one swipeable row on phones, wrapped on wider screens. */
function QuestionNavigator({ questions, idx, answers, onPick }: { questions: PublicQuestion[]; idx: number; answers: Record<string, string>; onPick: (i: number) => void }) {
  const { t } = useT()
  const row = useRef<HTMLDivElement>(null)
  // Keep the current question in view when the row scrolls sideways (phones). Only the row scrolls, never the page.
  useEffect(() => {
    const box = row.current
    const btn = box?.children[idx] as HTMLElement | undefined
    if (box && btn && box.scrollWidth > box.clientWidth) box.scrollTo({ left: btn.offsetLeft - box.clientWidth / 2 + btn.offsetWidth / 2, behavior: 'smooth' })
  }, [idx])
  return (
    <div ref={row} role="group" aria-label={t('Question navigator')} className="no-scrollbar relative -mx-4 mt-4 flex gap-1.5 overflow-x-auto px-4 py-1.5 sm:mx-0 sm:flex-wrap sm:overflow-visible sm:px-0">
      {questions.map((x, i) => (
        <button
          key={x.id}
          type="button"
          onClick={() => onPick(i)}
          aria-current={i === idx ? 'step' : undefined}
          aria-label={t(answers[x.id] ? 'Question {n}, answered' : 'Question {n}', { n: i + 1 })}
          className={clsx(
            'tabular size-9 shrink-0 rounded-xl text-sm font-semibold transition',
            i === idx
              ? 'bg-brand-600 text-white shadow-md shadow-brand-600/25 ring-2 ring-brand-300 ring-offset-2 ring-offset-surface dark:ring-brand-400/60'
              : answers[x.id]
                ? 'bg-brand-100 text-brand-800 hover:bg-brand-200 dark:bg-brand-500/20 dark:text-brand-100 dark:hover:bg-brand-500/30'
                : 'bg-surface-3 text-muted hover:text-ink',
          )}
        >{i + 1}</button>
      ))}
    </div>
  )
}

interface ClassicSaved {
  reasoning_tasks?: Record<string, import('../lib/types').ReasoningTask>
  responses?: Record<string, string[]>
  retention_day?: number
  written_task?: { prompt: string }
  written_answer?: string
  questions: PublicQuestion[]
  idx?: number
  answers?: Record<string, string>
  hinted?: Record<string, boolean>
  changes?: Record<string, number>
  firsts?: Record<string, string>
  seconds?: Record<string, number>
}

// -------------------------------------------------------------
// Full (classic) diagnostic
// -------------------------------------------------------------
interface ClassicStatus {
  session_id: string
  status: string
  report_id: string | null
}

export function ClassicTest() {
  const { sessionId } = useParams()
  return <ClassicAttempt key={sessionId} sessionId={sessionId!} />
}

function ClassicAttempt({ sessionId }: { sessionId: string }) {
  const navigate = useNavigate()
  const { t } = useT()
  const storeKey = `classic:${sessionId}`
  // Read once: questions plus any progress saved before a reload or a detour to another page.
  const [saved] = useState<ClassicSaved | null>(() => {
    try {
      return JSON.parse(sessionStorage.getItem(storeKey) ?? 'null')
    } catch {
      return null
    }
  })
  const questions: PublicQuestion[] = saved?.questions ?? []
  const [responses, setResponses] = useState<Record<string, string[]>>(saved?.responses ?? {})
  const task = saved?.written_task
  const [written, setWritten] = useState(saved?.written_answer ?? '')
  const total = questions.length + (task ? 1 : 0)
  const [idx, setIdx] = useState(Math.min(saved?.idx ?? 0, Math.max(total - 1, 0)))
  const [answers, setAnswers] = useState<Record<string, string>>(saved?.answers ?? {})
  const [photos, setPhotos] = useState<Record<string, string>>({})
  const [photoNote, setPhotoNote] = useState<string | null>(null)
  const [photoBusy, setPhotoBusy] = useState(0)
  const changes = useRef<Record<string, number>>(saved?.changes ?? {})
  // The option picked first for each question, kept apart from the final answer.
  const firsts = useRef<Record<string, string>>(saved?.firsts ?? {})
  // Questions where the student opened a hint before answering.
  const hinted = useRef<Record<string, boolean>>(saved?.hinted ?? {})
  const [confirm, setConfirm] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const submitted = useRef(false)
  const sending = useRef(false)
  // A newly generated test has questions only. Restored tabs may already have a completed attempt.
  const [lookup, setLookup] = useState<'checking' | 'pending' | 'unavailable' | 'closed' | null>(
    !questions.length || saved?.answers ? 'checking' : null,
  )
  const [report, setReport] = useState<{ id: string; result?: PipelineResponse } | null>(null)
  const q = questions[idx]
  const writingTask = saved?.reasoning_tasks?.[q?.id]
  const timer = useQuestionTimer(lookup || busy || report ? null : q?.id ?? null, saved?.seconds ?? {})
  const milestone = useMilestone(Object.keys(answers).length, questions.length)

  useEffect(() => {
    if (!report) return
    submitted.current = true
    try { sessionStorage.removeItem(storeKey) } catch { /* Storage can be disabled. */ }
    navigate(`/report/${report.id}`, { replace: true, state: report.result ? { result: report.result } : null })
  }, [report, storeKey, navigate])

  // Poll only this session. A newer assessment may have finished on another device.
  useEffect(() => {
    if (lookup !== 'checking') return
    const controller = new AbortController()
    const { signal } = controller
    let next: number | undefined
    let processing = false
    const deadline = window.setTimeout(() => {
      controller.abort()
      setLookup(processing ? 'pending' : 'unavailable')
    }, 30000)
    async function check() {
      try {
        const view = await api<ClassicStatus>(`/diagnostic/classic/${encodeURIComponent(sessionId)}`, { signal, cache: 'no-store' })
        if (signal.aborted) return
        if (view.session_id !== sessionId) return setLookup('unavailable')
        if (view.status === 'submitted' && view.report_id) {
          window.clearTimeout(deadline)
          setReport({ id: view.report_id })
        } else if (view.status === 'submitting') {
          processing = true
          next = window.setTimeout(check, 2000)
        } else if (view.status === 'open') {
          setLookup(null)
        } else {
          setLookup(view.status === 'submitted' ? 'unavailable' : 'closed')
        }
      } catch {
        if (!signal.aborted) setLookup('unavailable')
      }
    }
    void check()
    return () => {
      controller.abort()
      window.clearTimeout(next)
      window.clearTimeout(deadline)
    }
  }, [lookup, sessionId])

  // Keep progress in this tab's storage so a reload or a click on the sidebar loses nothing.
  // (Photos are not stored: they are too large.)
  useEffect(() => {
    if (!saved || submitted.current) return
    try {
      sessionStorage.setItem(storeKey, JSON.stringify({ ...saved, idx, answers, responses, written_answer: written, changes: changes.current, firsts: firsts.current, hinted: hinted.current, seconds: timer.totals }))
    } catch { /* storage full: progress simply is not saved */ }
  }, [saved, storeKey, idx, answers, responses, written, timer.totals])
  useLeaveWarning(Object.keys(photos).length > 0 && !busy)

  const select = useCallback((optionId: string) => {
    if (!q) return
    const previous = answers[q.id]
    if (!firsts.current[q.id]) firsts.current[q.id] = optionId
    if (previous && previous !== optionId) changes.current[q.id] = (changes.current[q.id] ?? 0) + 1
    setAnswers((a) => ({ ...a, [q.id]: optionId }))
  }, [q, answers])

  if (report) return <Spinner label={t('Opening your report…')} />
  if (lookup === 'checking') return <Spinner label={t('Checking your submission…')} />
  if (lookup) {
    const closed = lookup === 'closed'
    const title = closed ? t('This skill check is no longer open')
      : lookup === 'pending' ? t('Your report is still being prepared') : t('We could not check your result')
    return (
      <Card>
        <EmptyState icon={Gauge} title={title} action={
          <div className="flex flex-wrap items-center justify-center gap-3">
            {!closed && <Button onClick={() => setLookup('checking')}>{t('Check again')}</Button>}
            <Link to="/student" className="px-3 py-2 font-semibold text-brand-600 dark:text-brand-300">{t('Back to home')}</Link>
          </div>
        }>
          {closed ? t('It expired or was replaced by a newer test.') : t('Check again to look for this report without resending your answers.')}
        </EmptyState>
      </Card>
    )
  }
  if (busy) return <Spinner label={t('Submitting your answers…')} />

  if (!questions.length) {
    return <Card><EmptyState icon={Gauge} title={t("This test isn't available on this device")} action={<Link to="/diagnostic/new"><Button>{t('Start a new skill check')}</Button></Link>}>{t('This skill check was kept in another browser tab. Start a new one to continue.')}</EmptyState></Card>
  }

  const answered = Object.keys(answers).length
  const needed = task || saved?.retention_day ? questions.length : Math.max(1, Math.ceil(questions.length / 2))
  const shortAnswer = !!written.trim() && written.trim().length < 3
  const completed = answered + (task && written.trim().length >= 3 ? 1 : 0)
  const photoCount = Object.values(photos).filter(Boolean).length

  async function addPhoto(questionId: string, file: File) {
    setPhotoNote(null)
    setPhotoBusy((n) => n + 1)
    try {
      const data = await compressImage(file)
      setPhotos((p) => ({ ...p, [questionId]: data }))
    } catch {
      setPhotoNote(t("That photo couldn't be read. Try a JPG or PNG picture."))
    } finally {
      setPhotoBusy((n) => n - 1)
    }
  }

  async function submit() {
    if (sending.current || submitted.current) return
    sending.current = true
    setBusy(true)
    setError(null)
    try {
      const evidence_list = questions.filter((x) => answers[x.id]).map((x) => ({
        question_id: x.id,
        selected_option_id: answers[x.id],
        time_spent_seconds: clampSeconds(timer.totals[x.id]),
        answer_changes: Math.min(changes.current[x.id] ?? 0, 100),
        first_selected_option_id: firsts.current[x.id] ?? answers[x.id],
        hint_used: Boolean(hinted.current[x.id]),
        ...(photos[x.id] ? { rough_work_image_base64: photos[x.id] } : {}),
      }))
      const reasoning = Object.entries(responses)
        .filter(([,steps]) => steps.some(s => s.trim()))
        .map(([question_id, steps]) => ({ question_id, steps }))
      const res = await api<PipelineResponse>('/pipeline/evaluate', {
        method: 'POST', json: { session_id: sessionId, evidence_list, reasoning, written_answer: task ? written.trim() || undefined : undefined }, signal: AbortSignal.timeout?.(90000),
      })
      if (res?.report_id && (!res.session_id || res.session_id === sessionId)) {
        setReport({ id: res.report_id, result: res })
      } else {
        setLookup('checking')
      }
    } catch (e) {
      // A lost response does not mean grading failed. Check before enabling another submission.
      if (!(e instanceof ApiError) || e.status === 409 || e.status >= 500 || e.status < 400) {
        setError(t('Your test is still open. Please submit your answers again.'))
        setLookup('checking')
      } else {
        setError(e.message)
      }
    } finally {
      sending.current = false
      setBusy(false)
      setConfirm(false)
    }
  }

  return (
    <div className="mx-auto max-w-3xl">
      <div className="rounded-2xl border border-line bg-surface p-4 shadow-card sm:p-5">
        <div className="flex items-center justify-between gap-3 text-sm">
          <p className="font-semibold">{t('Question {n}', { n: idx + 1 })} <span className="font-medium text-muted">{t('of {total}', { total })}</span></p>
          <p className="tabular text-muted">{t('{n} answered', { n: completed })}</p>
        </div>
        <ProgressBar className="mt-3" value={completed / total} label={t('Answered')} color="linear-gradient(90deg, var(--series-1), var(--series-7))" />
        {saved?.retention_day && <p className="mt-3 text-sm font-semibold">{t('Day {n} memory check', {n: saved.retention_day})}</p>}
        <QuestionNavigator questions={questions} idx={idx} answers={answers} onPick={setIdx} />
        {task && <button type="button" className="mt-3 min-h-11 rounded-xl border border-line px-4 text-sm font-semibold aria-current:bg-surface-3"
          aria-current={idx === questions.length ? 'step' : undefined} onClick={() => setIdx(questions.length)}>
          {total} · {t('Create · Written task')} {completed > answered && '✓'}
        </button>}
      </div>
      <Toast message={milestone} />

      <Card className="mt-4 p-5 sm:p-8">
        {task && idx === questions.length ? <div className="space-y-4">
          <h2 className="font-semibold text-lg">{t('Create · Written task')}</h2>
          <label className="block leading-relaxed" htmlFor="written-response">{task.prompt}</label>
          <textarea className="block w-full rounded-xl border border-line-strong bg-surface-2 p-3 text-base" id="written-response"
            maxLength={3000} rows={7} value={written} onChange={event => setWritten(event.target.value)} />
          <p className="text-sm text-muted">{written.length}/3000 · {t('A teacher will mark this out of 3. You can also answer later from your report.')}</p>
          {shortAnswer && <Alert tone="warning">{t('Enter at least three characters or leave this blank.')}</Alert>}
        </div> : <>
        <QuestionCard question={q} selected={answers[q.id] ?? null} onSelect={select} seconds={timer.current} allowUnsure onHint={() => { hinted.current[q.id] = true }} />
        {writingTask && <fieldset className="mt-5 min-w-0 space-y-3 rounded-xl border border-line bg-surface-2 p-4">
          <legend className="px-1 font-semibold">{t('Explain your thinking')}</legend>
          <p className="text-xs text-muted">{t('Optional. Your teacher reviews this separately from your score.')}</p>
          {writingTask.prompts.map((prompt, step) => <label key={q.id + step} className="block text-sm font-medium">
            {t(prompt)}
            <textarea className="mt-1.5 block w-full resize-y rounded-xl border border-line-strong bg-surface p-3 text-base"
              maxLength={1000} rows={2} value={responses[q.id]?.[step] ?? ''} onChange={event => {
                const steps = [...(responses[q.id] ?? writingTask.prompts.map(() => ''))]
                steps[step] = event.target.value
                setResponses(prev => ({ ...prev, [q.id]: steps }))
              }} />
          </label>)}
        </fieldset>}
        <div className="mt-5 flex flex-wrap items-center gap-3 border-t border-line pt-4">
          {photos[q.id] ? (
            <>
              <img src={photos[q.id]} alt={t('Your rough work')} className="h-14 rounded-lg border border-line-strong" />
              <span className="min-w-0 flex-1 text-sm text-muted">{t('Rough work attached — AI will read your steps.')}</span>
              <button type="button" onClick={() => setPhotos(({ [q.id]: _drop, ...rest }) => rest)} className="grid size-10 place-items-center rounded-xl text-muted transition hover:bg-surface-3 hover:text-ink" aria-label={t('Remove photo')}><X className="size-4" /></button>
            </>
          ) : photoCount >= MAX_PHOTOS ? (
            <span className="text-sm text-muted">{t("You've attached {n} photos, the most the AI reads per test.", { n: MAX_PHOTOS })}</span>
          ) : (
            <label className="inline-flex min-h-10 cursor-pointer items-center gap-2 rounded-xl border border-dashed border-line-strong px-3.5 py-2 text-sm font-medium text-brand-700 transition hover:border-brand-400 hover:bg-brand-50 has-[:focus-visible]:ring-4 has-[:focus-visible]:ring-brand-500/30 dark:text-brand-300 dark:hover:bg-brand-500/10">
              {photoBusy > 0 ? <Loader2 className="size-4 shrink-0 animate-spin" /> : <Camera className="size-4 shrink-0" />}
              {photoBusy > 0 ? t('Adding photo…') : t('Add a photo of your rough work (optional)')}
              <input type="file" accept="image/*" className="sr-only" disabled={photoBusy > 0} onChange={(e) => {
                const f = e.target.files?.[0]
                e.target.value = ''
                if (f) addPhoto(q.id, f)
              }} />
            </label>
          )}
        </div>
        {photoNote && <p className="mt-2 text-sm text-[var(--status-critical)]">{photoNote}</p>}
        </>}
      </Card>

      {error && <div className="mt-4"><Alert tone="error">{error}</Alert></div>}
      <TestActions>
        <Button variant="secondary" size="lg" icon={ArrowLeft} disabled={idx === 0} onClick={() => setIdx(idx - 1)}>{t('Back')}</Button>
        {idx < total - 1 ? (
          <Button size="lg" className="flex-1 sm:flex-none" onClick={() => setIdx(idx + 1)}>{t('Next')} <ArrowRight className="size-4" /></Button>
        ) : (
          <Button size="lg" className="flex-1 sm:flex-none" icon={Send} disabled={shortAnswer} onClick={() => setConfirm(true)}>{t('Submit')}</Button>
        )}
      </TestActions>

      <Modal open={confirm} onClose={() => setConfirm(false)} title={completed === total ? t('Nice — every question answered! 🎉') : t('Submit your answers?')}>
        <p className="text-sm text-muted">
          {t('You answered')} <strong className="text-ink">{completed}</strong> {t('of {total} questions.', { total })}
          {task && answered < needed ? ' ' + t('Answer all 19 multiple-choice questions. You can choose “I’m not sure”.')
            : answered < needed
            ? ` ${t('Answer at least {n} so we have enough to go on.', { n: needed })}`
            : answered < questions.length && ` ${t('Questions you skip are left out.')}`}
        </p>
        {task && !written.trim() && <p className="mt-2 text-sm">{t('The combined score will wait for your written answer and teacher review.')}</p>}
        <ProgressBar className="mt-4" value={completed / total} label={t('Answered')} color="linear-gradient(90deg, var(--series-1), var(--series-7))" />
        <ModalActions>
          <Button variant="secondary" onClick={() => setConfirm(false)}>{t('Keep going')}</Button>
          <Button icon={completed === total ? PartyPopper : CheckCheck} loading={busy} disabled={shortAnswer || answered < needed || photoBusy > 0} onClick={submit}>{t('Submit & see results')}</Button>
        </ModalActions>
      </Modal>
    </div>
  )
}

// -------------------------------------------------------------
// Adaptive diagnostic
// -------------------------------------------------------------
const ANALYSING = [
  'Checking every answer…',
  'Finding the ideas you’ve already nailed…',
  'Tracing tricky spots back to their roots…',
  'Building your personal path forward…',
]

/** The wait while the report is built, with steps that move along so it never feels stuck. */
function AnalysingSteps() {
  const { t } = useT()
  const [step, setStep] = useState(0)
  useEffect(() => {
    const interval = setInterval(() => setStep((s) => Math.min(s + 1, ANALYSING.length - 1)), 1800)
    return () => clearInterval(interval)
  }, [])
  return (
    <>
      <div className="relative mx-auto grid size-16 place-items-center">
        <span className="absolute inset-0 animate-ping rounded-full bg-brand-400/20" />
        <span className="grid size-16 place-items-center rounded-full bg-gradient-to-br from-brand-500 to-violet-600 text-white shadow-lg shadow-brand-600/30"><Loader2 className="size-8 animate-spin" /></span>
      </div>
      <p className="mt-5 text-lg font-semibold">{t('Great job finishing! 🎉')}</p>
      <ul className="mx-auto mt-3 max-w-xs space-y-1.5 text-left text-sm" aria-live="polite">
        {ANALYSING.map((text, i) => (
          <li key={text} className={clsx('flex items-center gap-2 transition', i > step && 'opacity-30')}>
            {i < step ? <CheckCheck className="size-4 shrink-0 text-[var(--status-good)]" /> : i === step ? <Loader2 className="size-4 shrink-0 animate-spin text-brand-500" /> : <span className="size-4 shrink-0" />}
            {t(text)}
          </li>
        ))}
      </ul>
    </>
  )
}

export function AdaptiveTest() {
  const { sessionId } = useParams()
  const navigate = useNavigate()
  const { t } = useT()
  const { data: view, error, loading, setData, reload } = useApi<AdaptiveView>(`/diagnostic/adaptive/${sessionId}`)
  const [finishFailed, setFinishFailed] = useState(false)
  const [selected, setSelected] = useState<string | null>(null)
  const changes = useRef(0)
  const first = useRef<string | null>(null)
  const hintedNow = useRef(false)
  const [busy, setBusy] = useState(false)
  const [actionError, setActionError] = useState<string | null>(null)
  const q = view?.question ?? null
  const timer = useQuestionTimer(q?.id ?? null)
  const milestone = useMilestone(view?.progress.answered ?? 0, view?.progress.max_questions ?? 0)

  useEffect(() => {
    setSelected(null)
    changes.current = 0
    first.current = null
    try {
      hintedNow.current = sessionStorage.getItem('adaptive-hint-' + sessionId) === q?.id
    } catch { hintedNow.current = false }
  }, [q?.id, sessionId])

  const select = useCallback((id: string) => {
    if (selected && selected !== id) changes.current += 1
    if (!first.current) first.current = id
    setSelected(id)
  }, [selected])

  const finish = useCallback(async () => {
    setBusy(true)
    setActionError(null)
    try {
      const res = await post<PipelineResponse>(`/diagnostic/adaptive/${sessionId}/finish`)
      navigate(`/report/${res.report_id}`, { state: { result: res }, replace: true })
    } catch (e) {
      // Already submitted (a lost response, another tab): reload the session, which now points at the report.
      if (e instanceof ApiError && e.status === 409) reload()
      setActionError(e instanceof ApiError ? e.message : t('Could not finish'))
      setFinishFailed(true)
      setBusy(false)
    }
  }, [sessionId, navigate, reload, t])

  // Finish automatically once, when the last answer is in. A failure shows a retry button instead of looping.
  const autoFinished = useRef(false)
  useEffect(() => {
    if (view?.progress.done && view.status === 'open' && !autoFinished.current) {
      autoFinished.current = true
      finish()
    }
  }, [view, finish])

  // The test was already submitted: go straight to its report.
  useEffect(() => {
    if (view?.status === 'submitted' && view.report_id) navigate(`/report/${view.report_id}`, { replace: true })
  }, [view, navigate])

  async function submitAnswer() {
    if (!q || !selected) return
    setBusy(true)
    setActionError(null)
    try {
      const next = await post<AdaptiveView>(`/diagnostic/adaptive/${sessionId}/answer`, {
        question_id: q.id, selected_option_id: selected, time_spent_seconds: clampSeconds(timer.totals[q.id]), answer_changes: Math.min(changes.current, 100),
        first_selected_option_id: first.current ?? selected, hint_used: hintedNow.current,
      })
      setData(next)
    } catch (e) {
      // Out of step with the server (answered in another tab, lost response): fetch the real current question.
      if (e instanceof ApiError && e.status === 409) reload()
      setActionError(e instanceof ApiError ? e.message : t('Could not save your answer'))
    } finally {
      setBusy(false)
    }
  }

  if (loading && !view) return <Spinner />
  if (error) return <ErrorState error={error} />
  if (!view) return null
  if (view.status === 'submitted' || view.status === 'submitting') return <Spinner label={t('Opening your report…')} />
  if (view.status !== 'open') return <Card><EmptyState icon={CheckCheck} title={t('This skill check is no longer open')} action={<Link to="/diagnostic/new"><Button>{t('Start a new skill check')}</Button></Link>}>{t('It expired or was replaced by a newer test.')}</EmptyState></Card>

  const p = view.progress

  if (p.done || !q) {
    return (
      <Card className="mx-auto max-w-lg px-6 py-10 text-center sm:p-10">
        {finishFailed && !busy ? (
          <>
            <p className="text-lg font-semibold">{t('Your answers are saved')}</p>
            <p className="mt-1 text-sm text-muted">{t("We couldn't build your report just now.")}</p>
            {actionError && <div className="mt-4"><Alert tone="error">{actionError}</Alert></div>}
            <div className="mt-5"><Button onClick={finish}>{t('Try again')}</Button></div>
          </>
        ) : (
          <>
            <AnalysingSteps />
          </>
        )}
      </Card>
    )
  }

  return (
    <div className="mx-auto max-w-3xl">
      <div className="rounded-2xl border border-line bg-surface p-4 shadow-card sm:p-5">
        <div className="flex flex-wrap items-center justify-between gap-x-4 gap-y-2">
          <p className="text-sm font-semibold">{t('Question {n}', { n: p.answered + 1 })} <span className="font-medium text-muted">· {t('up to {n}', { n: p.max_questions })}</span></p>
        </div>
        <ProgressBar className="mt-3" value={p.answered / p.max_questions} label={t('Progress')} color="linear-gradient(90deg, var(--series-1), var(--series-7))" />
        <p className="mt-2.5 text-xs text-muted">{t('Not an exam: the questions adapt to you, and it ends once it has seen enough.')}</p>
      </div>
      <Toast message={milestone} />

      <Card className="mt-4 p-5 sm:p-8">
        <QuestionCard question={q} selected={selected} onSelect={select} seconds={timer.current} disabled={busy} allowUnsure onHint={() => {
          hintedNow.current = true
          try { sessionStorage.setItem('adaptive-hint-' + sessionId, q.id) } catch { /* Storage disabled */ }
        }} />
      </Card>

      {actionError && <div className="mt-4"><Alert tone="error">{actionError}</Alert></div>}
      <TestActions>
        <Button variant="ghost" size="lg" onClick={finish} disabled={busy || p.answered < Math.min(p.min_questions, p.max_questions)}>{t('Finish early')}</Button>
        <Button size="lg" className="flex-1 sm:flex-none" onClick={submitAnswer} disabled={!selected} loading={busy}>{t('Confirm answer')} <ArrowRight className="size-4" /></Button>
      </TestActions>
    </div>
  )
}
