import clsx from 'clsx'
import { CheckCircle2, Hourglass, Lightbulb, LockOpen, PartyPopper, Send, XCircle } from 'lucide-react'
import { useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { FollowupStatusBadge, FollowupSteps, RubricLine } from '../components/Followups'
import { OUTCOME, VERDICT } from '../lib/followups'
import { Alert, Button, Card, CardHeader, ErrorState, PageHeader, Spinner, StatusBadge, Textarea } from '../components/ui'
import { ApiError, post } from '../lib/api'
import { dateShort } from '../lib/format'
import { useApi } from '../lib/hooks'
import { useT } from '../lib/i18n'
import type { FollowupDetail, LoopItem, LoopStage } from '../lib/types'

const HELP: Record<string, string> = {
  on_own: 'On their own',
  after_hint: 'After a hint',
  second_try: 'On the second try',
  after_solution: 'Needed the solution',
}

export default function FollowupPage() {
  const { followupId } = useParams()
  const { t } = useT()
  const { data, error, loading, reload } = useApi<FollowupDetail>(`/followups/${followupId}`)
  const [fresh, setFresh] = useState<FollowupDetail | null>(null)
  const f = fresh && fresh.id === followupId ? fresh : data
  if (loading && !f) return <Spinner />
  if (error && !f) return <ErrorState error={error} onRetry={reload} />
  if (!f) return null
  const refresh = (next: FollowupDetail) => setFresh(next)
  return (
    <div className="mx-auto max-w-3xl space-y-5">
      <PageHeader
        eyebrow={t('Follow-up')}
        title={f.loop?.title ?? f.title}
        subtitle={f.is_student ? t('A few short steps to check and fix one idea.') : `${f.student_name ?? ''} · ${t('Started {date}', { date: dateShort(f.created_at) })}`}
        action={<FollowupStatusBadge status={f.status} />}
      />
      <FollowupSteps f={f} />
      {f.is_student ? <StudentLoop f={f} onChange={refresh} /> : f.loop ? <StaffReview f={f} onChange={refresh} /> : <ParentView f={f} />}
    </div>
  )
}

// ---------------------------------------------------------------------------------------------------------------
// Student: one stage at a time, one question at a time
// ---------------------------------------------------------------------------------------------------------------
function StudentLoop({ f, onChange }: { f: FollowupDetail; onChange: (f: FollowupDetail) => void }) {
  const { t } = useT()
  const loop = f.loop!
  if (loop.stage === 'done') {
    const outcome = f.summary?.outcome ? OUTCOME[f.summary.outcome] : null
    return (
      <Card className="px-6 py-10 text-center">
        <span className="mx-auto grid size-16 animate-pop place-items-center rounded-2xl bg-gradient-to-br from-amber-400 to-orange-500 text-white shadow-lg shadow-orange-500/25"><PartyPopper className="size-8" /></span>
        <p className="mt-4 text-xl font-bold">{t('All done. Well worked!')}</p>
        {outcome && <p className="mx-auto mt-1 max-w-md text-muted">{t(outcome.text)}</p>}
        <Link to="/student" className="mt-6 inline-block"><Button size="lg">{t('Back to home')}</Button></Link>
      </Card>
    )
  }
  if (loop.stage === 'recheck' && !loop.recheck_open) {
    return (
      <Card className="px-6 py-10 text-center">
        <span className="mx-auto grid size-16 place-items-center rounded-2xl bg-gradient-to-br from-brand-500 to-violet-600 text-white shadow-lg shadow-brand-600/25"><Hourglass className="size-8" /></span>
        <p className="mt-4 text-xl font-bold">{t('See you in a week')}</p>
        <p className="mx-auto mt-1 max-w-md text-muted">{t('One more question on {date}, to see what you remember. Nothing to do until then.', { date: dateShort(loop.recheck_due_at) })}</p>
        <Link to="/student" className="mt-6 inline-block"><Button variant="secondary" size="lg">{t('Back to home')}</Button></Link>
      </Card>
    )
  }
  const stage = loop.stages.find((s) => s.id === loop.stage)!
  return (
    <Card>
      <CardHeader title={stage.title} subtitle={stage.intro ?? undefined} />
      <div className="space-y-5 p-5 pt-3">
        {stage.example && <Example example={stage.example} />}
        {stage.items.map((item) => item.id === loop.current_item_id
          ? <AnswerForm key={item.id} f={f} item={item} stage={stage} onChange={onChange} />
          : <AnsweredItem key={item.id} item={item} />)}
      </div>
    </Card>
  )
}

function Example({ example }: { example: NonNullable<LoopStage['example']> }) {
  const { t } = useT()
  return (
    <div className="rounded-2xl border border-brand-500/15 bg-brand-50/70 p-4 dark:bg-brand-500/10 sm:p-5">
      <p className="mb-3 font-semibold">{example.title}</p>
      <div className="flex flex-col gap-4 sm:flex-row sm:items-start">
        {example.figure && <Figure {...example.figure} />}
        <ol className="min-w-0 list-decimal space-y-1.5 pl-5 text-sm leading-relaxed">{example.steps.map((s) => <li key={s}>{s}</li>)}</ol>
      </div>
      <p className="mt-3 flex gap-2 rounded-xl bg-surface p-3 text-sm font-medium shadow-card"><Lightbulb className="mt-0.5 size-4 shrink-0 text-amber-500" />{example.tip}</p>
      <p className="mt-2 text-xs text-muted">{t('Orange line: the perimeter (around). Squares: the area (cover).')}</p>
    </div>
  )
}

/** A rectangle drawn in unit squares, with its border marked: the perimeter goes around, the area fills it. */
function Figure({ length, breadth, unit }: { length: number; breadth: number; unit: string }) {
  const s = 22
  const w = length * s
  const h = breadth * s
  return (
    <svg width={w + 40} height={h + 40} viewBox={`-20 -20 ${w + 40} ${h + 40}`} role="img" aria-label={`${length} ${unit} × ${breadth} ${unit}`} className="h-auto max-w-full shrink-0">
      {Array.from({ length: length * breadth }, (_, n) => (
        <rect key={n} x={(n % length) * s} y={Math.floor(n / length) * s} width={s} height={s} fill="var(--series-1)" fillOpacity={0.18} stroke="var(--series-1)" strokeOpacity={0.5} />
      ))}
      <rect x={0} y={0} width={w} height={h} fill="none" stroke="#f97316" strokeWidth={4} rx={2} />
      <text x={w / 2} y={-6} textAnchor="middle" fontSize={12} fill="currentColor">{length} {unit}</text>
      <text x={-6} y={h / 2} textAnchor="end" dominantBaseline="middle" fontSize={12} fill="currentColor">{breadth}</text>
    </svg>
  )
}

function AnswerForm({ f, item, stage, onChange }: { f: FollowupDetail; item: LoopItem; stage: LoopStage; onChange: (f: FollowupDetail) => void }) {
  const { t } = useT()
  const [choice, setChoice] = useState<string | null>(null)
  const [explanation, setExplanation] = useState('')
  const [text, setText] = useState('')
  const [hintOpen, setHintOpen] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const firstTry = !item.answer?.tries?.length

  async function submit() {
    setBusy(true)
    setError(null)
    try {
      const body = item.kind === 'text'
        ? { item_id: item.id, text }
        : { item_id: item.id, option_id: choice, explanation: item.explain && firstTry ? explanation : undefined, used_hint: hintOpen }
      const res = await post<{ followup: FollowupDetail }>(`/followups/${f.id}/answer`, body)
      setChoice(null)
      onChange(res.followup)
    } catch (e) {
      setError(e instanceof ApiError ? e.message : t('Could not save the answer'))
    } finally {
      setBusy(false)
    }
  }

  const tried = new Set(item.answer?.tries ?? [])
  return (
    <div className="rounded-2xl border-2 border-brand-500/30 bg-surface p-4 sm:p-5">
      <p className="text-[15px] font-semibold leading-relaxed">{item.prompt}</p>
      {item.kind === 'choice' ? (
        <>
          {item.cue && <div className="mt-3"><Alert tone="warning">{item.cue}</Alert></div>}
          <div className="mt-4 grid grid-cols-1 gap-2.5 sm:grid-cols-2" role="radiogroup" aria-label={t('Answer options')}>
            {item.options!.map((o, n) => (
              <button key={o.id} type="button" role="radio" aria-checked={choice === o.id} disabled={tried.has(o.id)}
                onClick={() => setChoice(o.id)}
                className={clsx('flex min-h-12 items-center gap-3 rounded-xl border-2 px-3 py-2.5 text-left text-[15px] leading-snug transition disabled:opacity-40',
                  choice === o.id ? 'border-brand-500 bg-brand-50 shadow-md shadow-brand-500/10 dark:bg-brand-500/15' : 'border-line hover:border-brand-300 hover:bg-surface-2')}>
                <span className={clsx('grid size-8 shrink-0 place-items-center rounded-lg text-xs font-bold transition-colors', choice === o.id ? 'bg-gradient-to-br from-brand-500 to-violet-600 text-white' : 'bg-surface-3 text-muted')}>{'ABCD'[n]}</span>
                <span className="min-w-0 flex-1">{o.text}</span>
              </button>
            ))}
          </div>
          {item.explain && firstTry && (
            <Textarea className="mt-3" label={item.explain_prompt ?? t('How did you decide?')} rows={2} maxLength={600} value={explanation} onChange={(e) => setExplanation(e.target.value)} placeholder={t('In your own words (optional)')} />
          )}
          {stage.id === 'teach' && item.hint && hintOpen && <p className="mt-3 flex gap-2 rounded-xl bg-amber-50 p-3 text-sm animate-fade-in dark:bg-amber-500/10"><Lightbulb className="mt-0.5 size-4 shrink-0 text-amber-500" />{item.hint}</p>}
        </>
      ) : (
        <Textarea className="mt-3" rows={3} maxLength={600} value={text} onChange={(e) => setText(e.target.value)} placeholder={t('Write a few words')} />
      )}
      {error && <p className="mt-2 text-sm text-[var(--status-critical)]">{error}</p>}
      <div className="mt-5 flex flex-col-reverse items-stretch gap-3 sm:flex-row sm:items-center">
        <Button size="lg" icon={Send} className="w-full sm:w-auto" loading={busy} disabled={item.kind === 'choice' ? !choice : text.trim().length < 3} onClick={submit}>{t('Submit')}</Button>
        {stage.id === 'teach' && item.hint && !hintOpen && (
          <button type="button" className="inline-flex min-h-10 items-center justify-center gap-1.5 rounded-full bg-amber-50 px-3.5 text-sm font-semibold text-amber-800 transition hover:bg-amber-100 dark:bg-amber-500/10 dark:text-amber-200 dark:hover:bg-amber-500/20" onClick={() => setHintOpen(true)}><Lightbulb className="size-4" />{t('Show a hint')}</button>
        )}
      </div>
    </div>
  )
}

function AnsweredItem({ item, staff = false, lesson = false }: { item: LoopItem; staff?: boolean; lesson?: boolean }) {
  const { t } = useT()
  const a = item.answer
  const text = (id?: string | null) => item.options?.find((o) => o.id === id)?.text ?? '—'
  return (
    <div className="rounded-2xl border border-line bg-surface-2/60 p-4 text-sm">
      <p className="font-medium">{item.prompt}</p>
      {item.kind === 'text' ? <p className="mt-2 italic">“{a?.text ?? '—'}”</p> : !a ? (
        <p className="mt-2 text-muted">{t('Not answered yet')}</p>
      ) : (
        <div className="mt-2 space-y-1">
          {(a.tries ?? []).map((id, n) => {
            const right = id === item.correct_option_id
            return (
              <p key={`${id}-${n}`} className="flex items-center gap-2">
                {right ? <CheckCircle2 className="size-4 shrink-0 text-[var(--status-good)]" aria-label={t('Right')} /> : <XCircle className="size-4 shrink-0 text-[var(--status-critical)]" aria-label={t('Not yet')} />}
                {(a.tries?.length ?? 0) > 1 && <span className="text-muted">{t('Try {n}', { n: n + 1 })}:</span>}
                {text(id)}
                {staff && !right && item.fails?.[id]?.length ? <span className="text-xs text-muted">({item.fails[id].join(', ')})</span> : null}
              </p>
            )
          })}
          {!a.correct && item.correct_option_id && <p className="text-muted">{t('Right answer')}: {text(item.correct_option_id)}</p>}
          {item.solution && <p className="text-muted">{item.solution}</p>}
          {a.explanation && <p className="italic">“{a.explanation}”</p>}
          {staff && lesson && a.help && <p className="text-xs text-muted">{t(HELP[a.help] ?? a.help)}</p>}
        </div>
      )}
    </div>
  )
}

// ---------------------------------------------------------------------------------------------------------------
// Staff: every answer, the rubric, the verdict
// ---------------------------------------------------------------------------------------------------------------
function StaffReview({ f, onChange }: { f: FollowupDetail; onChange: (f: FollowupDetail) => void }) {
  const { t } = useT()
  const loop = f.loop!
  const labels = Object.fromEntries(loop.rubric.map((r) => [r.id, r.label]))
  const auto = f.summary?.recheck?.rubric ?? f.summary?.apply?.rubric ?? f.summary?.verify?.rubric ?? null
  const [rubric, setRubric] = useState<Record<string, boolean>>(f.teacher_rubric ?? auto ?? Object.fromEntries(loop.rubric.map((r) => [r.id, false])))
  const [note, setNote] = useState(f.verdict_note ?? '')
  const [busy, setBusy] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)

  async function act(path: string, body: unknown, key: string) {
    setBusy(key)
    setError(null)
    try {
      onChange(await post<FollowupDetail>(`/followups/${f.id}/${path}`, body))
    } catch (e) {
      setError(e instanceof ApiError ? e.message : t('Could not save'))
    } finally {
      setBusy(null)
    }
  }
  const s = f.summary
  const outcome = s?.outcome ? OUTCOME[s.outcome] : null
  return (
    <div className="space-y-5">
      {s?.check_suggests && !f.verdict && (
        <Alert tone="info">{s.check_suggests === 'seen'
          ? t('The check shows the mix-up: {right} of {n} right. Confirm the finding or change it below.', { right: s.verify!.right, n: s.verify!.total })
          : t('The check did not show the mix-up (both right). The lesson was skipped. You may mark the finding as not seen.')}</Alert>
      )}
      {outcome && <Alert tone={s?.outcome === 'secure' ? 'success' : 'warning'}>{t(outcome.text)}</Alert>}

      <Card>
        <CardHeader title={t('Your review')} subtitle={t('The rubric fills itself in from the answers; change it if the working shows otherwise.')} />
        <div className="grid grid-cols-1 gap-5 p-5 pt-3 md:grid-cols-2">
          <div className="space-y-3 text-sm">
            {(['verify', 'apply', 'recheck'] as const).map((k) => s?.[k] && (
              <div key={k}>
                <p className="font-medium">{t({ verify: 'Check', apply: 'Try alone', recheck: 'One week later' }[k])} · {t('{right} of {n} right', { right: s[k]!.right, n: s[k]!.total })}</p>
                <RubricLine rubric={s[k]!.rubric} labels={labels} />
              </div>
            ))}
            {s?.teach && <p>{t('Lesson')}: {t('{a} on their own, {b} after a hint, {c} on the second try, {d} needed the solution', { a: s.teach.on_own, b: s.teach.after_hint, c: s.teach.second_try, d: s.teach.after_solution })}</p>}
          </div>
          <div className="space-y-3">
            <fieldset className="space-y-1.5 text-sm">
              <legend className="mb-1 font-medium">{t('Rubric (your judgement)')}</legend>
              {loop.rubric.map((r) => (
                <label key={r.id} className="flex cursor-pointer items-start gap-2.5 rounded-lg py-1">
                  <input type="checkbox" className="mt-0.5 size-4 shrink-0 accent-brand-600" checked={!!rubric[r.id]} onChange={(e) => setRubric({ ...rubric, [r.id]: e.target.checked })} />
                  {r.label}
                </label>
              ))}
            </fieldset>
            <Textarea label={t('Note (for staff only)')} rows={2} maxLength={1000} value={note} onChange={(e) => setNote(e.target.value)} />
            <div className="flex flex-wrap gap-2">
              {(['confirmed', 'revised', 'dismissed'] as const).map((v) => (
                <Button key={v} size="sm" variant={f.verdict === v ? 'primary' : 'secondary'} loading={busy === v}
                  disabled={v !== 'dismissed' && f.status === 'not_started'}
                  onClick={() => act('review', { verdict: v, note, rubric }, v)}>{t(VERDICT[v])}</Button>
              ))}
            </div>
            <div className="flex flex-wrap gap-2">
              <Button size="sm" variant="secondary" loading={busy === 'save'} onClick={() => act('review', { note, rubric }, 'save')}>{t('Save rubric and note')}</Button>
              {f.status === 'waiting_week' && <Button size="sm" variant="secondary" icon={LockOpen} loading={busy === 'unlock'} onClick={() => act('unlock-recheck', {}, 'unlock')}>{t('Open the recheck now')}</Button>}
              {f.status === 'to_review' && <Button size="sm" icon={CheckCircle2} loading={busy === 'close'} onClick={() => act('review', { note, rubric, close: true }, 'close')}>{t('Close the follow-up')}</Button>}
            </div>
            {error && <p className="text-sm text-[var(--status-critical)]">{error}</p>}
          </div>
        </div>
      </Card>

      {loop.stages.filter((st) => st.reached).map((st) => (
        <Card key={st.id}>
          <CardHeader title={st.title} action={st.skipped ? <StatusBadge status="neutral" label={t('Skipped: no mix-up')} /> : undefined} />
          <div className="space-y-3 p-5 pt-3">
            {st.id === 'recheck' && loop.stage === 'recheck' && !loop.recheck_open && (
              <p className="text-sm text-muted">{t('Opens {date}.', { date: dateShort(loop.recheck_due_at) })}</p>
            )}
            {!st.skipped && st.items.map((item) => <AnsweredItem key={item.id} item={item} staff lesson={st.id === 'teach'} />)}
          </div>
        </Card>
      ))}
    </div>
  )
}

function ParentView({ f }: { f: FollowupDetail }) {
  const { t } = useT()
  const outcome = f.summary?.outcome ? OUTCOME[f.summary.outcome] : null
  return (
    <Card className="space-y-2 p-5 text-sm leading-relaxed">
      <p>{t('Your child is doing a short follow-up set by the teacher: a check, a lesson if needed, work alone and a recheck a week later.')}</p>
      {f.summary?.reflection && <p>{t('Their tip')}: <span className="italic">“{f.summary.reflection}”</span></p>}
      {outcome && <p className="font-medium">{t(outcome.text)}</p>}
    </Card>
  )
}
