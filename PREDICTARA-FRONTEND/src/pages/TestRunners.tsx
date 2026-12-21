import clsx from 'clsx'
import { ArrowLeft, ArrowRight, Camera, CheckCheck, Gauge, Loader2, PartyPopper, Send, X } from 'lucide-react'
import { useCallback, useEffect, useRef, useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import QuestionCard from '../components/QuestionCard'
import { Toast } from '../components/fun'
import { useMilestone } from '../lib/fun'
import { useT } from '../lib/i18n'
import { Alert, Button, Card, EmptyState, ErrorState, Modal, ProgressBar, Spinner } from '../components/ui'
import { ApiError, post } from '../lib/api'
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

interface ClassicSaved {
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
export function ClassicTest() {
  const { sessionId } = useParams()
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
  const [idx, setIdx] = useState(Math.min(saved?.idx ?? 0, Math.max(questions.length - 1, 0)))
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
  const q = questions[idx]
  const timer = useQuestionTimer(q?.id ?? null, saved?.seconds ?? {})
  const milestone = useMilestone(Object.keys(answers).length, questions.length)

  // Keep progress in this tab's storage so a reload or a click on the sidebar loses nothing.
  // (Photos are not stored: they are too large.)
  useEffect(() => {
    if (!saved || submitted.current) return
    try {
      sessionStorage.setItem(storeKey, JSON.stringify({ ...saved, idx, answers, changes: changes.current, firsts: firsts.current, hinted: hinted.current, seconds: timer.totals }))
    } catch { /* storage full: progress simply is not saved */ }
  }, [saved, storeKey, idx, answers, timer.totals])
  useLeaveWarning(Object.keys(photos).length > 0 && !busy)

  const select = useCallback((optionId: string) => {
    if (!q) return
    const previous = answers[q.id]
    if (!firsts.current[q.id]) firsts.current[q.id] = optionId
    if (previous && previous !== optionId) changes.current[q.id] = (changes.current[q.id] ?? 0) + 1
    setAnswers((a) => ({ ...a, [q.id]: optionId }))
  }, [q, answers])

  if (!questions.length) {
    return <Card><EmptyState icon={Gauge} title={t("This test isn't available on this device")} action={<Link to="/diagnostic/new"><Button>{t('Start a new skill check')}</Button></Link>}>{t('This skill check was kept in another browser tab. Start a new one to continue.')}</EmptyState></Card>
  }

  const answered = Object.keys(answers).length
  const needed = Math.max(1, Math.ceil(questions.length / 2))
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
      const res = await post<PipelineResponse>('/pipeline/evaluate', { session_id: sessionId, evidence_list })
      submitted.current = true
      sessionStorage.removeItem(storeKey)
      navigate(`/report/${res.report_id}`, { state: { result: res } })
    } catch (e) {
      setError(e instanceof ApiError ? e.message : t('Submission failed'))
      setBusy(false)
      setConfirm(false)
    }
  }

  return (
    <div className="mx-auto max-w-3xl">
      <div className="mb-4 flex items-center justify-between text-sm">
        <span className="font-medium">{t('Question {n}', { n: idx + 1 })} <span className="text-[var(--text-secondary)]">{t('of {total}', { total: questions.length })}</span></span>
        <span className="text-[var(--text-secondary)]">{t('{n} answered', { n: answered })}</span>
      </div>
      <ProgressBar value={answered / questions.length} label={t('Answered')} color="linear-gradient(90deg, var(--series-1), var(--series-7))" />
      <Toast message={milestone} />

      <div className="mt-4 flex flex-wrap gap-1.5" aria-label={t('Question navigator')}>
        {questions.map((x, i) => (
          <button
            key={x.id}
            onClick={() => setIdx(i)}
            aria-label={t(answers[x.id] ? 'Question {n}, answered' : 'Question {n}', { n: i + 1 })}
            className={clsx(
              'size-7 rounded-md text-xs font-medium transition',
              i === idx ? 'bg-brand-600 text-white ring-2 ring-brand-300' : answers[x.id] ? 'bg-brand-100 text-brand-800 dark:bg-brand-900/50 dark:text-brand-200' : 'bg-black/[0.05] dark:bg-white/10',
            )}
          >{i + 1}</button>
        ))}
      </div>

      <Card className="mt-6 p-6 sm:p-8">
        <QuestionCard question={q} selected={answers[q.id] ?? null} onSelect={select} seconds={timer.current} allowUnsure onHint={() => { hinted.current[q.id] = true }} />
        <div className="mt-4 flex items-center gap-3 border-t border-black/5 pt-4 dark:border-white/10">
          {photos[q.id] ? (
            <>
              <img src={photos[q.id]} alt={t('Your rough work')} className="h-14 rounded-lg border border-black/10 dark:border-white/15" />
              <span className="text-sm text-[var(--text-secondary)]">{t('Rough work attached — AI will read your steps.')}</span>
              <button onClick={() => setPhotos(({ [q.id]: _drop, ...rest }) => rest)} className="ml-auto rounded-lg p-1.5 hover:bg-black/5 dark:hover:bg-white/10" aria-label={t('Remove photo')}><X className="size-4" /></button>
            </>
          ) : photoCount >= MAX_PHOTOS ? (
            <span className="text-sm text-[var(--text-secondary)]">{t("You've attached {n} photos, the most the AI reads per test.", { n: MAX_PHOTOS })}</span>
          ) : (
            <label className="inline-flex cursor-pointer items-center gap-2 text-sm font-medium text-brand-600 hover:underline dark:text-brand-300">
              <Camera className="size-4" /> {photoBusy > 0 ? t('Adding photo…') : t('Add a photo of your rough work (optional)')}
              <input type="file" accept="image/*" className="sr-only" disabled={photoBusy > 0} onChange={(e) => {
                const f = e.target.files?.[0]
                e.target.value = ''
                if (f) addPhoto(q.id, f)
              }} />
            </label>
          )}
        </div>
        {photoNote && <p className="mt-2 text-sm text-[var(--status-critical)]">{photoNote}</p>}
      </Card>

      {error && <div className="mt-4"><Alert tone="error">{error}</Alert></div>}
      <div className="mt-6 flex items-center justify-between">
        <Button variant="secondary" icon={ArrowLeft} disabled={idx === 0} onClick={() => setIdx(idx - 1)}>{t('Back')}</Button>
        {idx < questions.length - 1 ? (
          <Button onClick={() => setIdx(idx + 1)}>{t('Next')} <ArrowRight className="size-4" /></Button>
        ) : (
          <Button icon={Send} onClick={() => setConfirm(true)}>{t('Submit')}</Button>
        )}
      </div>

      <Modal open={confirm} onClose={() => setConfirm(false)} title={answered === questions.length ? t('Nice — every question answered! 🎉') : t('Submit your answers?')}>
        <p className="text-sm text-[var(--text-secondary)]">
          {t('You answered')} <strong className="text-[var(--text-primary)]">{answered}</strong> {t('of {total} questions.', { total: questions.length })}
          {answered < needed
            ? ` ${t('Answer at least {n} so we have enough to go on.', { n: needed })}`
            : answered < questions.length && ` ${t('Questions you skip are left out.')}`}
        </p>
        <div className="mt-6 flex justify-end gap-2">
          <Button variant="secondary" onClick={() => setConfirm(false)}>{t('Keep going')}</Button>
          <Button icon={answered === questions.length ? PartyPopper : CheckCheck} loading={busy} disabled={answered < needed || photoBusy > 0} onClick={submit}>{t('Submit & see results')}</Button>
        </div>
      </Modal>
    </div>
  )
}

// -------------------------------------------------------------
// Adaptive diagnostic
// -------------------------------------------------------------
const LEVELS = ['easy', 'medium', 'hard', 'advanced']

/** A short "level up" message when the adaptive test moves to harder questions (it only does that after right answers). */
function useLevelUp(level: string | undefined) {
  const { t } = useT()
  const [msg, setMsg] = useState<string | null>(null)
  const prev = useRef(level)
  useEffect(() => {
    const before = LEVELS.indexOf(prev.current ?? '')
    prev.current = level
    if (!level || before < 0 || LEVELS.indexOf(level) <= before) return
    setMsg(t('Level up! ⚡ On to {level} questions — you’re doing well', { level: t(level) }))
    const timeout = setTimeout(() => setMsg(null), 3000)
    return () => clearTimeout(timeout)
  }, [level, t])
  return msg
}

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
  const levelUp = useLevelUp(view?.progress.current_level)
  const milestone = useMilestone(view?.progress.answered ?? 0, view?.progress.max_questions ?? 0)

  useEffect(() => {
    setSelected(null)
    changes.current = 0
    first.current = null
    hintedNow.current = false
  }, [q?.id])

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
  const levelIdx = LEVELS.indexOf(p.current_level)

  if (p.done || !q) {
    return (
      <Card className="mx-auto max-w-lg p-10 text-center">
        {finishFailed && !busy ? (
          <>
            <p className="text-lg font-semibold">{t('Your answers are saved')}</p>
            <p className="mt-1 text-sm text-[var(--text-secondary)]">{t("We couldn't build your report just now.")}</p>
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
      <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
        <div>
          <p className="text-sm font-medium">{t('Question {n}', { n: p.answered + 1 })} <span className="text-[var(--text-secondary)]">· {t('up to {n}', { n: p.max_questions })}</span></p>
          <p className="text-xs text-[var(--text-secondary)]">{t('Not an exam: the questions adapt to you, and it ends once it has seen enough.')}</p>
        </div>
        <div className="flex items-center gap-2" aria-label={t('Current difficulty: {level}', { level: t(p.current_level) })}>
          <Gauge className="size-4 text-[var(--text-secondary)]" />
          {LEVELS.map((l, i) => (
            <span key={l} title={t(l)} className={clsx('h-2 w-6 rounded-full transition', i <= levelIdx ? 'bg-gradient-to-r from-brand-500 to-violet-500' : 'bg-black/10 dark:bg-white/10')} />
          ))}
          <span className="text-xs capitalize text-[var(--text-secondary)]">{t(p.current_level)}</span>
        </div>
      </div>
      <ProgressBar value={p.answered / p.max_questions} label={t('Progress')} color="linear-gradient(90deg, var(--series-1), var(--series-7))" />
      <Toast message={levelUp ?? milestone} />

      <Card className="mt-6 p-6 sm:p-8">
        <QuestionCard question={q} selected={selected} onSelect={select} seconds={timer.current} disabled={busy} allowUnsure onHint={() => { hintedNow.current = true }} />
      </Card>

      {actionError && <div className="mt-4"><Alert tone="error">{actionError}</Alert></div>}
      <div className="mt-6 flex items-center justify-between">
        <Button variant="ghost" onClick={finish} disabled={busy || p.answered < Math.min(p.min_questions, p.max_questions)}>{t('Finish early')}</Button>
        <Button size="lg" onClick={submitAnswer} disabled={!selected} loading={busy}>{t('Confirm answer')} <ArrowRight
 className="size-4" /></Button>
      </div>
    </div>
  )
}
