import clsx from 'clsx'
import { ArrowRight, BookOpenCheck, Brain, CalendarClock, CheckCircle2, School } from 'lucide-react'
import { useState, type FormEvent } from 'react'
import { Link } from 'react-router-dom'
import { ApiError, post, qs } from '../lib/api'
import { dateShort } from '../lib/format'
import { tr, useT } from '../lib/i18n'
import { useApi } from '../lib/hooks'
import type { ClassInfo, MyAssignment } from '../lib/types'
import { Alert, Button, Card, CardHeader, Input, Pill } from './ui'

/** Where "Start" goes: a skill check opens with the chapter (or topic) already picked; a lesson opens that lesson. */
function assignmentLink(a: MyAssignment) {
  if (a.kind === 'lesson' && a.concept_id) return `/practice?concept=${encodeURIComponent(a.concept_id)}`
  return `/diagnostic/new${qs({ grade: a.grade_level, subject: a.subject, chapters: a.chapter_ids?.join(','), chapter: a.chapter_id, concept: a.concept_id })}`
}

function dueText(a: MyAssignment) {
  if (!a.due_at) return null
  const days = Math.ceil((new Date(a.due_at).getTime() - Date.now()) / 86400000)
  if (a.overdue) return { text: tr('Was due {date}', { date: dateShort(a.due_at) }), urgent: true }
  if (days <= 0) return { text: tr('Due today'), urgent: true }
  if (days === 1) return { text: tr('Due tomorrow'), urgent: true }
  return { text: tr('Due {date}', { date: dateShort(a.due_at) }), urgent: false }
}

/** The student's Home: work their teachers set, plus a box to join a class with a code. */
export function MyClassWork() {
  const work = useApi<{ assignments: MyAssignment[] }>('/student/assignments')
  const classes = useApi<{ classes: ClassInfo[] }>('/classes')
  const [showDone, setShowDone] = useState(false)
  const { t } = useT()
  if (!work.data || !classes.data) return null
  const all = work.data.assignments
  const todo = all.filter((a) => a.status !== 'done')
  const done = all.filter((a) => a.status === 'done')
  const inClass = classes.data.classes.length > 0
  const reload = () => { work.reload(); classes.reload() }

  if (!inClass) return <JoinClass onJoined={reload} />
  const teachers = classes.data.classes.map(c => [c.name, c.name.toLowerCase().includes(c.subject.toLowerCase()) ? null : c.subject, c.teacher_name].filter(Boolean).join(' · ')).join(', ')
  if (all.length === 0) {
    return (
      <Card className="flex flex-wrap items-center gap-3 p-4 text-sm animate-fade-up">
        <School className="size-5 text-brand-600 dark:text-brand-300" />
        <span className="flex-1">{t("You're in {classes}. Work your teacher sets will show up here.", { classes: teachers })}</span>
        <JoinClass compact onJoined={reload} />
      </Card>
    )
  }

  const shown = showDone ? all : todo
  return (
    <Card className="animate-fade-up">
      <CardHeader icon={CalendarClock} title={t('From your teacher')}
        subtitle={todo.length ? t(todo.length === 1 ? '{n} thing to do' : '{n} things to do', { n: todo.length }) : t('All done. Well done!')}
        action={<JoinClass compact onJoined={reload} />} />
      <p className="px-5 pb-3 text-sm text-muted">{teachers}</p>
      {shown.length === 0 ? (
        <div className="m-5 mt-3 flex items-center gap-3 rounded-xl bg-emerald-50 p-4 text-sm dark:bg-emerald-500/10"><CheckCircle2 className="size-5 text-[var(--status-good)]" /> {t("You've finished everything your teacher set.")} 🎉</div>
      ) : (
        <ul className="grid grid-cols-1 gap-3 p-5 pt-3 sm:grid-cols-2">
          {shown.map((a) => {
            const due = a.status !== 'done' ? dueText(a) : null
            const Icon = a.kind === 'lesson' ? BookOpenCheck : Brain
            return (
              <li key={a.id} className={clsx('flex flex-col rounded-xl border p-4', a.status === 'done' ? 'border-emerald-500/30 bg-emerald-50/60 dark:bg-emerald-500/10' : 'border-line')}>
                <div className="flex items-start gap-3">
                  <span className="grid size-9 shrink-0 place-items-center rounded-lg bg-brand-50 text-brand-600 dark:bg-brand-500/15 dark:text-brand-300"><Icon className="size-4" /></span>
                  <div className="min-w-0 flex-1">
                    <p className="font-medium">{a.title}</p>
                    <div className="mt-1 flex flex-wrap gap-1.5">
                      <Pill>{a.class_name}</Pill>
                      {due && <Pill className={due.urgent ? 'bg-amber-100 text-amber-900 dark:bg-amber-500/20 dark:text-amber-100' : ''}>{due.text}</Pill>}
                      {a.status === 'started' && <Pill>{t('Started')}</Pill>}
                    </div>
                  </div>
                  {a.status === 'done' && <CheckCircle2 className="size-5 shrink-0 text-[var(--status-good)]" aria-label={t('Done')} />}
                </div>
                {a.note && <p className="mt-2 text-sm text-muted">“{a.note}”</p>}
                {a.status !== 'done' && (
                  <Link to={assignmentLink(a)} className="mt-3 self-start">
                    <Button size="sm">{a.status === 'started' ? t('Continue') : t('Start')} <ArrowRight className="size-4" /></Button>
                  </Link>
                )}
              </li>
            )
          })}
        </ul>
      )}
      {done.length > 0 && (
        <div className="px-5 pb-4"><button className="text-sm font-medium text-brand-700 hover:underline dark:text-brand-300" onClick={() => setShowDone(!showDone)}>{showDone ? t('Hide finished') : t('Show finished ({n})', { n: done.length })}</button></div>
      )}
    </Card>
  )
}

function JoinClass({ compact, onJoined }: { compact?: boolean; onJoined: () => void }) {
  const [open, setOpen] = useState(!compact)
  const [code, setCode] = useState('')
  const [busy, setBusy] = useState(false)
  const [msg, setMsg] = useState<{ tone: 'success' | 'error'; text: string } | null>(null)
  const { t } = useT()

  async function join(e: FormEvent) {
    e.preventDefault()
    setBusy(true)
    setMsg(null)
    try {
      const res = await post<{ message: string }>('/classes/join', { code: code.trim() })
      setMsg({ tone: 'success', text: res.message })
      setCode('')
      onJoined()
    } catch (err) {
      setMsg({ tone: 'error', text: err instanceof ApiError ? err.message : t('Could not join the class') })
    } finally {
      setBusy(false)
    }
  }

  if (compact && !open) {
    return <button onClick={() => setOpen(true)} className="whitespace-nowrap text-sm font-medium text-brand-700 hover:underline dark:text-brand-300">{t('Join a class')}</button>
  }
  const form = (
    <form onSubmit={join} className="flex w-full items-end gap-2 sm:w-auto">
      <div className="min-w-0 flex-1 sm:w-40 sm:flex-none">
        <Input aria-label={t('Class code')} placeholder={t('Class code')} autoCapitalize="characters" autoComplete="off" maxLength={12} className="font-mono uppercase tracking-widest" value={code} onChange={(e) => setCode(e.target.value)} autoFocus={compact} />
      </div>
      <Button type="submit" size="md" className="min-h-11 sm:min-h-10" loading={busy} disabled={code.trim().length < 4}>{t('Join')}</Button>
    </form>
  )
  if (compact) return <div className="space-y-2">{form}{msg && <Alert tone={msg.tone}>{msg.text}</Alert>}</div>
  return (
    <Card className="flex flex-col gap-4 p-5 animate-fade-up sm:flex-row sm:items-center">
      <span className="grid size-11 shrink-0 place-items-center rounded-2xl bg-brand-50 text-brand-600 ring-1 ring-inset ring-brand-500/10 dark:bg-brand-500/15 dark:text-brand-300"><School className="size-5" /></span>
      <div className="min-w-0 flex-1">
        <p className="font-semibold">{t('Join your class')}</p>
        <p className="text-sm text-muted">{t('Got a code from your teacher? Type it here to see the work they set.')}</p>
        {msg && <div className="mt-2"><Alert tone={msg.tone}>{msg.text}</Alert></div>}
      </div>
      {form}
    </Card>
  )
}
