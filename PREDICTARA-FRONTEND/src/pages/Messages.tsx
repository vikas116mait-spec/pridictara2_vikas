import clsx from 'clsx'
import { ArrowLeft, MessageCircle, MessageSquare, RefreshCw, Send, Smartphone, Sparkles } from 'lucide-react'
import { useEffect, useRef, useState, type FormEvent } from 'react'
import { useSearchParams } from 'react-router-dom'
import { Alert, Button, Card, EmptyState, ErrorState, Input, PageHeader, Pill, Spinner, Textarea } from '../components/ui'
import { ApiError, post, put } from '../lib/api'
import { useAuth } from '../lib/auth'
import { dateTime, timeAgo } from '../lib/format'
import { MESSAGES_CHANGED, useApi } from '../lib/hooks'
import { useT } from '../lib/i18n'
import type { ContactSettings, Message, Thread, ThreadDetail } from '../lib/types'

const announce = () => window.dispatchEvent(new Event(MESSAGES_CHANGED))

export default function MessagesPage() {
  const { user } = useAuth()
  const { t } = useT()
  const parent = user?.role === 'PARENT'
  const [params, setParams] = useSearchParams()
  const threads = useApi<{ threads: Thread[]; unread_total: number }>('/messages/threads')
  const list = threads.data?.threads ?? []
  // A parent with one child goes straight into that conversation.
  const selected = params.get('student') ?? (parent && list.length === 1 ? list[0].student_id : null)

  if (threads.loading && !threads.data) return <Spinner />
  if (threads.error) return <ErrorState error={threads.error} onRetry={threads.reload} />

  return (
    <div>
      <PageHeader eyebrow={parent ? t('Family') : t('Teacher')} title={t('Messages')}
        subtitle={parent ? t("Notes and progress updates from your child's teachers. You can reply here.") : t('Conversations with parents, one per student. Start one from a class list.')} />
      <div className="grid gap-4 lg:grid-cols-[18rem_1fr]">
        <Card className={clsx('overflow-hidden', selected && 'hidden lg:block')}>
          {list.length === 0 ? (
            <EmptyState icon={MessageSquare} title={parent ? t('No children linked yet') : t('No conversations yet')}>
              {parent ? t("Ask your school to link your account to your child's.") : t('Open a class and press the message icon next to a student, or use "Message parents".')}
            </EmptyState>
          ) : (
            <ul className="divide-y divide-black/5 dark:divide-white/5">
              {list.map((th) => (
                <li key={th.student_id}>
                  <button onClick={() => setParams({ student: th.student_id })} aria-current={selected === th.student_id}
                    className={clsx('flex w-full items-start gap-3 px-4 py-3 text-left transition', selected === th.student_id ? 'bg-brand-50 dark:bg-brand-900/30' : 'hover:bg-black/[0.03] dark:hover:bg-white/[0.04]')}>
                    <span className="grid size-9 shrink-0 place-items-center rounded-full bg-gradient-to-br from-brand-500 to-violet-600 text-sm font-semibold text-white">{th.student_name[0]}</span>
                    <span className="min-w-0 flex-1">
                      <span className="flex items-center justify-between gap-2">
                        <span className={clsx('truncate text-sm', th.unread ? 'font-semibold' : 'font-medium')}>{parent ? th.student_name : t("{name}'s parents", { name: th.student_name })}</span>
                        {th.last && <span className="shrink-0 text-xs text-[var(--text-secondary)]">{timeAgo(th.last.created_at)}</span>}
                      </span>
                      <span className="mt-0.5 flex items-center gap-2">
                        <span className="line-clamp-1 flex-1 text-xs text-[var(--text-secondary)]">{th.last ? `${th.last.mine ? t('You') : th.last.sender_name}: ${th.last.body}` : t('No messages yet')}</span>
                        {th.unread > 0 && <span className="grid h-5 min-w-5 place-items-center rounded-full bg-brand-600 px-1.5 text-[11px] font-semibold text-white">{th.unread}</span>}
                      </span>
                    </span>
                  </button>
                </li>
              ))}
            </ul>
          )}
        </Card>

        <div className={clsx(!selected && 'hidden lg:block')}>
          {selected ? (
            <Conversation key={selected} studentId={selected} parent={parent} showBack={!(parent && list.length === 1)}
              onBack={() => setParams({})} onChanged={() => { threads.reload(); announce() }} />
          ) : (
            <Card><EmptyState icon={MessageCircle} title={t('Pick a conversation')}>{t('Choose a name on the left to read and reply.')}</EmptyState></Card>
          )}
        </div>
      </div>
      {parent && <WhatsAppSettings />}
    </div>
  )
}

function Conversation({ studentId, parent, showBack, onBack, onChanged }: { studentId: string; parent: boolean; showBack: boolean; onBack: () => void; onChanged: () => void }) {
  const { t } = useT()
  const { data, error, loading, reload, setData } = useApi<ThreadDetail>(`/messages/thread/${studentId}`)
  const [body, setBody] = useState('')
  const [busy, setBusy] = useState(false)
  const [sendError, setSendError] = useState<string | null>(null)
  const [notice, setNotice] = useState<string | null>(null)
  const end = useRef<HTMLDivElement>(null)
  const count = data?.messages.length ?? 0

  // Opening a conversation marks it read on the server: refresh the counts once it has loaded.
  const loaded = Boolean(data)
  useEffect(() => { if (loaded) onChanged() }, [loaded]) // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { end.current?.scrollIntoView({ block: 'nearest' }) }, [count])

  async function send(e: FormEvent) {
    e.preventDefault()
    if (!body.trim()) return
    setBusy(true)
    setSendError(null)
    try {
      const res = await post<{ message: Message }>(`/messages/thread/${studentId}`, { body })
      setData((d) => (d ? { ...d, messages: [...d.messages, res.message] } : d))
      setBody('')
      onChanged()
    } catch (err) {
      setSendError(err instanceof ApiError ? err.message : t('Could not send the message'))
    } finally {
      setBusy(false)
    }
  }

  async function sendProgress() {
    setBusy(true)
    setSendError(null)
    try {
      const res = await post<{ message: string }>('/messages/progress', { student_id: studentId })
      setNotice(res.message)
      reload()
      onChanged()
    } catch (err) {
      setSendError(err instanceof ApiError ? err.message : t('Could not send the update'))
    } finally {
      setBusy(false)
    }
  }

  if (loading && !data) return <Card><Spinner /></Card>
  if (error) return <ErrorState error={error} onRetry={reload} />
  if (!data) return null

  return (
    <Card className="flex min-h-[28rem] flex-col">
      <div className="flex flex-wrap items-center gap-3 border-b border-black/5 px-5 py-3 dark:border-white/10">
        {showBack && <button onClick={onBack} className="rounded-lg p-1 lg:hidden" aria-label={t('Back to conversations')}><ArrowLeft className="size-5" /></button>}
        <div className="min-w-0 flex-1">
          <p className="font-semibold">{parent ? t('About {name}', { name: data.student_name }) : t("{name}'s parents", { name: data.student_name })}</p>
          <p className="text-xs text-[var(--text-secondary)]">{parent ? t('Your messages go to all of their teachers.') : data.has_parent ? t('Parents linked to this student read this.') : t('No parent account is linked yet. They will see this once one is.')}</p>
        </div>
        <button onClick={reload} className="rounded-lg p-1.5 text-[var(--text-secondary)] hover:bg-black/5 dark:hover:bg-white/10" aria-label={t('Refresh')} title={t('Refresh')}><RefreshCw className="size-4" /></button>
        {!parent && <Button size="sm" variant="secondary" icon={Sparkles} loading={busy} onClick={sendProgress}>{t('Send progress update')}</Button>}
      </div>

      <div className="flex-1 space-y-3 overflow-y-auto px-5 py-4" aria-live="polite">
        {data.messages.length === 0 && <p className="py-10 text-center text-sm text-[var(--text-secondary)]">{t('No messages yet.')} {parent ? t('Write to the teacher below.') : t('Write a note, or send a progress update.')}</p>}
        {data.messages.map((m) => (
          <div key={m.id} className={clsx('flex', m.mine ? 'justify-end' : 'justify-start')}>
            <div className={clsx('max-w-[85%] rounded-2xl px-4 py-2.5 text-sm', m.mine ? 'rounded-br-md bg-brand-600 text-white' : 'rounded-bl-md bg-black/[0.05] dark:bg-white/[0.07]')}>
              <p className={clsx('mb-0.5 flex items-center gap-2 text-xs', m.mine ? 'text-white/80' : 'text-[var(--text-secondary)]')}>
                <span className="font-medium">{m.mine ? t('You') : m.sender_name}{!m.mine && m.sender_role !== 'PARENT' ? ` · ${t('teacher')}` : ''}</span>
                {m.kind === 'progress' && <Pill className={m.mine ? 'bg-white/20 text-white' : ''}>{t('Progress update')}</Pill>}
              </p>
              <p className="whitespace-pre-wrap">{m.body}</p>
              <p className={clsx('mt-1 text-[11px]', m.mine ? 'text-white/70' : 'text-[var(--text-secondary)]')}>{dateTime(m.created_at)}{deliveredOnWhatsApp(m) ? ` · ${t('also sent on WhatsApp')}` : ''}</p>
            </div>
          </div>
        ))}
        <div ref={end} />
      </div>

      <form onSubmit={send} className="space-y-2 border-t border-black/5 p-4 dark:border-white/10">
        {notice && <Alert tone="success">{notice}</Alert>}
        {sendError && <Alert tone="error">{sendError}</Alert>}
        <div className="flex items-end gap-2">
          <div className="flex-1">
            <Textarea aria-label={t('Your message')} rows={2} maxLength={2000} className="min-h-0" placeholder={parent ? t('Write to the teacher…') : t('Write to the parents…')}
              value={body} onChange={(e) => setBody(e.target.value)}
              onKeyDown={(e) => { if (e.key === 'Enter' && (e.ctrlKey || e.metaKey)) send(e) }} />
          </div>
          <Button type="submit" icon={Send} loading={busy} disabled={!body.trim()}>{t('Send')}</Button>
        </div>
      </form>
    </Card>
  )
}

function deliveredOnWhatsApp(m: Message) {
  const w = m.delivery?.whatsapp
  return Boolean(w && typeof w === 'object' && Object.values(w as Record<string, string>).includes('sent'))
}

/** A parent's WhatsApp number and consent. Sending is switched off on the server for now; the number is kept for later. */
function WhatsAppSettings() {
  const { t } = useT()
  const { data, setData } = useApi<ContactSettings>('/messages/contact')
  const [number, setNumber] = useState<string | null>(null)
  const [optIn, setOptIn] = useState<boolean | null>(null)
  const [busy, setBusy] = useState(false)
  const [msg, setMsg] = useState<{ tone: 'success' | 'error'; text: string } | null>(null)
  if (!data) return null
  const shownNumber = number ?? data.whatsapp_number ?? ''
  const shownOptIn = optIn ?? data.whatsapp_opt_in

  async function save(e: FormEvent) {
    e.preventDefault()
    setBusy(true)
    setMsg(null)
    try {
      const res = await put<ContactSettings>('/messages/contact', { whatsapp_number: shownNumber.trim() || null, whatsapp_opt_in: shownOptIn })
      setData(res)
      setNumber(null)
      setOptIn(null)
      setMsg({ tone: 'success', text: t('Saved.') })
    } catch (err) {
      setMsg({ tone: 'error', text: err instanceof ApiError ? err.message : t('Could not save') })
    } finally {
      setBusy(false)
    }
  }

  return (
    <Card className="mt-6 p-5">
      <div className="flex items-start gap-3">
        <span className="grid size-9 shrink-0 place-items-center rounded-lg bg-emerald-50 text-emerald-600 dark:bg-emerald-500/10 dark:text-emerald-300"><Smartphone className="size-4" /></span>
        <div className="flex-1">
          <div className="flex flex-wrap items-center gap-2">
            <p className="font-semibold">{t('WhatsApp updates')}</p>
            {!data.whatsapp_live && <Pill>{t('Coming soon')}</Pill>}
          </div>
          <p className="mt-0.5 text-sm text-[var(--text-secondary)]">
            {data.whatsapp_live
              ? t("Get teachers' notes and progress updates on WhatsApp as well as here.")
              : t('Soon you can get these messages on WhatsApp too. Add your number now and we will start once it is ready. Messages always stay here as well.')}
          </p>
          <form onSubmit={save} className="mt-4 flex flex-col gap-3 sm:flex-row sm:items-end">
            <div className="sm:w-64"><Input label={t('Mobile number')} inputMode="tel" autoComplete="tel" placeholder="98765 43210" maxLength={20} value={shownNumber} onChange={(e) => setNumber(e.target.value)} /></div>
            <label className="flex items-center gap-2 pb-2 text-sm">
              <input type="checkbox" className="size-4 accent-[var(--color-brand-600)]" checked={shownOptIn} onChange={(e) => setOptIn(e.target.checked)} />
              {t('Yes, send me updates on WhatsApp')}
            </label>
            <Button type="submit" variant="secondary" loading={busy} className="sm:ml-auto">{t('Save')}</Button>
          </form>
          {msg && <div className="mt-3"><Alert tone={msg.tone}>{msg.text}</Alert></div>}
        </div>
      </div>
    </Card>
  )
}
