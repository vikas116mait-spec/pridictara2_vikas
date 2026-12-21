import clsx from 'clsx'
import { Bot, Send, Sparkles, X } from 'lucide-react'
import { createContext, useCallback, useContext, useEffect, useRef, useState, type FormEvent, type ReactNode } from 'react'
import { ApiError, post } from '../lib/api'
import { useT } from '../lib/i18n'
import { useLocation } from 'react-router-dom'
import { Markdown } from './ui'

interface TutorContextInput {
  concept_id?: string
  concept_name?: string
  question_id?: string
  question_title?: string
  selected_option_id?: string
  report_id?: string
  starter?: string
}

interface Msg {
  role: 'student' | 'tutor'
  content: string
  source?: string
}

const TutorContext = createContext<{ open: (ctx?: TutorContextInput) => void } | null>(null)

// eslint-disable-next-line react-refresh/only-export-components
export function useTutor() {
  const ctx = useContext(TutorContext)
  if (!ctx) throw new Error('useTutor must be used inside TutorProvider')
  return ctx
}

const SUGGESTIONS = ['Explain this simply', 'Give me a hint', 'Why was my answer wrong?', 'Show me a similar example']

export function TutorProvider({ children, showLauncher = true, raised = false }: { children: ReactNode; showLauncher?: boolean; raised?: boolean }) {
  const { t } = useT()
  const [isOpen, setOpen] = useState(false)
  const [ctx, setCtx] = useState<TutorContextInput>({})
  const [messages, setMessages] = useState<Msg[]>([])
  const [input, setInput] = useState('')
  const [busy, setBusy] = useState(false)
  const endRef = useRef<HTMLDivElement>(null)
  const { pathname } = useLocation()
  // Tests have their own "Get a hint" link per question; the floating button would cover the answer buttons.
  // Follow-ups too: the check and the recheck are done alone, and the lesson has its own hints.
  const inTest = pathname.startsWith('/test/') || pathname.startsWith('/followup/')

  // A new page is a new conversation: never carry one question's context (or chat) over to another.
  useEffect(() => {
    setOpen(false)
    ctxRef.current = {}
    conversation.current++
    setCtx({})
    setMessages([])
    setInput('')
  }, [pathname])

  const ctxRef = useRef(ctx)
  // Bumped whenever the topic changes, so a late reply to the old topic is dropped instead of appended.
  const conversation = useRef(0)
  const open = useCallback((next: TutorContextInput = {}) => {
    const prev = ctxRef.current
    if (prev.question_id !== next.question_id || prev.concept_id !== next.concept_id) {
      conversation.current++
      setMessages([])
    }
    ctxRef.current = next
    setCtx(next)
    setInput(next.starter ?? '')
    setOpen(true)
  }, [])

  useEffect(() => {
    // Braces matter: scrollIntoView may return a Promise, which must not be returned as the effect cleanup.
    endRef.current?.scrollIntoView({ behavior: 'smooth' })
  }, [messages, busy])

  async function send(text: string) {
    const message = text.trim()
    if (!message || busy) return
    const history = messages.slice(-10).map(({ role, content }) => ({ role, content: content.slice(0, 2000) }))
    setMessages((m) => [...m, { role: 'student', content: message }])
    setInput('')
    setBusy(true)
    const asked = conversation.current
    try {
      const res = await post<{ reply: string; source: string }>('/tutor/ask', {
        message,
        concept_id: ctx.concept_id,
        question_id: ctx.question_id,
        selected_option_id: ctx.selected_option_id,
        report_id: ctx.report_id,
        history,
      })
      if (asked === conversation.current) setMessages((m) => [...m, { role: 'tutor', content: res.reply, source: res.source }])
    } catch (e) {
      const msg = e instanceof ApiError ? e.message : t('Something went wrong.')
      if (asked === conversation.current) setMessages((m) => [...m, { role: 'tutor', content: `⚠️ ${msg}` }])
    } finally {
      setBusy(false)
    }
  }

  const onSubmit = (e: FormEvent) => {
    e.preventDefault()
    send(input)
  }

  const topic = ctx.question_title ?? ctx.concept_name

  return (
    <TutorContext.Provider value={{ open }}>
      {children}
      {showLauncher && !inTest && <button
        onClick={() => open({})}
        className={clsx(
          'fixed right-5 z-40 flex items-center gap-2 rounded-full bg-gradient-to-r from-brand-600 to-violet-600 px-4 py-3 text-sm font-semibold text-white shadow-lg shadow-brand-600/30 transition hover:scale-105',
          // Above the phone bottom bar when there is one.
          raised ? 'bottom-24 lg:bottom-5' : 'bottom-5',
          isOpen && 'pointer-events-none opacity-0',
        )}
        aria-label={t('Open AI tutor')}
      >
        <Sparkles className="size-4" /> {t('Ask Tutor')}
      </button>}

      {/* The clipping layer keeps the closed drawer, parked off-screen, from widening the page on phones. */}
      <div className="pointer-events-none fixed inset-0 z-50 overflow-hidden">
      <aside
        className={clsx(
          'pointer-events-auto absolute inset-y-0 right-0 flex w-full max-w-md flex-col border-l border-black/10 bg-[var(--surface-1)] shadow-2xl transition-[transform,visibility] duration-300 dark:border-white/10',
          isOpen ? 'visible translate-x-0' : 'invisible translate-x-full',
        )}
        aria-hidden={!isOpen}
        aria-label={t('AI tutor')}
      >
        <header className="flex items-center justify-between border-b border-black/5 px-5 py-4 dark:border-white/10">
          <div className="flex items-center gap-3">
            <span className="grid size-9 place-items-center rounded-xl bg-gradient-to-br from-brand-500 to-violet-600 text-white">
              <Bot className="size-5" />
            </span>
            <div>
              <p className="font-semibold">{t('Predictara Tutor')}</p>
              <p className="text-xs text-[var(--text-secondary)]">{topic ? t('About: {topic}', { topic }) : t('Ask anything about your topics')}</p>
            </div>
          </div>
          <button onClick={() => setOpen(false)} className="rounded-lg p-2 hover:bg-black/5 dark:hover:bg-white/10" aria-label={t('Close tutor')}>
            <X className="size-5" />
          </button>
        </header>

        <div className="flex-1 space-y-4 overflow-y-auto px-5 py-4" aria-live="polite">
          {messages.length === 0 && (
            <div className="rounded-2xl bg-gradient-to-br from-brand-50 to-violet-50 p-4 text-sm dark:from-brand-900/30 dark:to-violet-900/20">
              <p className="font-medium">{t("Hi! I'm your study buddy. 👋")}</p>
              <p className="mt-1 text-[var(--text-secondary)]">
                {t("I give hints during tests and full explanations once you've answered. Try one of these:")}
              </p>
              <div className="mt-3 flex flex-wrap gap-2">
                {SUGGESTIONS.map((s) => (
                  <button key={s} onClick={() => send(t(s))} className="rounded-full border border-black/10 bg-[var(--surface-1)] px-3 py-1 text-xs hover:border-brand-500 dark:border-white/15">
                    {t(s)}
                  </button>
                ))}
              </div>
            </div>
          )}
          {messages.map((m, i) => (
            <div key={i} className={clsx('flex animate-fade-up', m.role === 'student' ? 'justify-end' : 'justify-start')}>
              <div
                className={clsx(
                  'max-w-[85%] rounded-2xl px-4 py-2.5 text-sm',
                  m.role === 'student' ? 'rounded-br-md bg-brand-600 text-white' : 'rounded-bl-md bg-black/[0.04] dark:bg-white/[0.07]',
                )}
              >
                {m.role === 'tutor' ? <Markdown>{m.content}</Markdown> : m.content}
                {m.source === 'fallback' && <p className="mt-1 text-[10px] uppercase tracking-wide text-[var(--text-secondary)]">{t('offline hint mode')}</p>}
              </div>
            </div>
          ))}
          {busy && (
            <div className="flex gap-1 px-2" aria-label={t('Tutor is typing')}>
              {[0, 1, 2].map((i) => (
                <span key={i} className="size-2 animate-bounce rounded-full bg-brand-400" style={{ animationDelay: `${i * 120}ms` }} />
              ))}
            </div>
          )}
          <div ref={endRef} />
        </div>

        <form onSubmit={onSubmit} className="flex gap-2 border-t border-black/5 p-4 dark:border-white/10">
          <input
            value={input}
            onChange={(e) => setInput(e.target.value)}
            maxLength={1000}
            placeholder={t('Ask a question…')}
            className="flex-1 rounded-xl border border-black/10 bg-transparent px-3 py-2 text-sm outline-none focus:border-brand-500 dark:border-white/15"
            aria-label={t('Message')}
          />
          <button type="submit" disabled={busy || !input.trim()} className="grid size-10 place-items-center rounded-xl bg-brand-600 text-white disabled:opacity-50" aria-label={t('Send')}>

            <Send className="size-4" />
          </button>
        </form>
      </aside>
      </div>
    </TutorContext.Provider>
  )
}
