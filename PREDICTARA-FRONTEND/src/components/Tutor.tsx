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
  class_help?: boolean
  class_id?: string
  starter?: string
}

interface Msg {
  role: 'student' | 'tutor'
  content: string
  source?: string
}

const TutorContext = createContext<{ open: (ctx?: TutorContextInput) => void; launcher: boolean } | null>(null)

/** Tests have their own "Get a hint" per question, and follow-ups are done alone: no tutor button there. */
const isQuietPage = (pathname: string) => pathname.startsWith('/test/') || pathname.startsWith('/followup/')

// eslint-disable-next-line react-refresh/only-export-components
export function useTutor() {
  const ctx = useContext(TutorContext)
  if (!ctx) throw new Error('useTutor must be used inside TutorProvider')
  return ctx
}

function suggestions(ctx: TutorContextInput, inTest: boolean) {
  if (ctx.class_id) return ['Which chapters can I teach?', 'Suggest a short activity for the first chapter', 'How do I set work?']
  if (ctx.class_help) return ['How do I create a class?', 'Which grades and subjects are available?', 'How do I add students?']
  if (inTest) return ['Give me a hint']
  if (ctx.report_id) return ['Why was my answer wrong?', 'Show me a similar example']
  if (ctx.question_id || ctx.concept_id) return ['Explain this simply', 'Give me a hint', 'Show me a similar example']
  return ['How do I add 1/2 and 1/3?', 'How are area and perimeter different?']
}

/**
 * The tutor button for the phone and tablet top bar. The floating button is desktop-only: on a phone it sat on top of
 * page content (such as the Join button for a class code).
 */
export function TutorTopBarButton() {
  const { t } = useT()
  const ctx = useContext(TutorContext)
  const { pathname } = useLocation()
  if (!ctx?.launcher || isQuietPage(pathname)) return null
  return (
    <button type="button" onClick={() => ctx.open({})}
      className="inline-flex h-9 items-center gap-1.5 rounded-full bg-gradient-to-r from-brand-600 to-violet-600 px-3.5 text-sm font-semibold text-white shadow-md shadow-brand-600/25 transition active:scale-95">
      <Sparkles className="size-4" aria-hidden /> <span className="max-[359px]:sr-only">{t('Ask Tutor')}</span>
    </button>
  )
}

export function TutorProvider({ children, showLauncher = true }: { children: ReactNode; showLauncher?: boolean }) {
  const { t } = useT()
  const [isOpen, setOpen] = useState(false)
  const [ctx, setCtx] = useState<TutorContextInput>({})
  const [messages, setMessages] = useState<Msg[]>([])
  const [input, setInput] = useState('')
  const [busy, setBusy] = useState(false)
  const endRef = useRef<HTMLDivElement>(null)
  const { pathname } = useLocation()
  const inTest = isQuietPage(pathname)

  const ctxRef = useRef(ctx)
  // Bumped whenever the topic changes, so a late reply to the old topic is dropped instead of appended.
  const conversation = useRef(0)

  // A new page is a new conversation: never carry one question's context (or chat) over to another.
  useEffect(() => {
    setOpen(false)
    ctxRef.current = {}
    conversation.current++
    setBusy(false)
    setCtx({})
    setMessages([])
    setInput('')
  }, [pathname])

  const open = useCallback((next: TutorContextInput = {}) => {
    const prev = ctxRef.current
    if (prev.question_id !== next.question_id || prev.concept_id !== next.concept_id ||
        prev.report_id !== next.report_id || prev.selected_option_id !== next.selected_option_id ||
        prev.class_id !== next.class_id || prev.class_help !== next.class_help || prev.question_title !== next.question_title) {
      conversation.current++
      setBusy(false)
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
        class_id: ctx.class_id,
        history,
      })
      if (asked === conversation.current) setMessages((m) => [...m, { role: 'tutor', content: res.reply, source: res.source }])
    } catch (e) {
      const msg = e instanceof ApiError ? e.message : t('Something went wrong.')
      if (asked === conversation.current) setMessages((m) => [...m, { role: 'tutor', content: `⚠️ ${msg}` }])
    } finally {
      if (asked === conversation.current) setBusy(false)
    }
  }

  const onSubmit = (e: FormEvent) => {
    e.preventDefault()
    send(input)
  }

  const topic = ctx.question_title ?? ctx.concept_name

  return (
    <TutorContext.Provider value={{ open, launcher: showLauncher }}>
      {children}
      {showLauncher && !inTest && <button
        type="button"
        onClick={() => open({})}
        className={clsx(
          'fixed bottom-6 right-6 z-40 hidden items-center gap-2 rounded-full bg-gradient-to-br from-brand-600 to-violet-600 px-5 py-3.5 text-sm font-semibold text-white shadow-xl shadow-brand-600/30 ring-1 ring-white/25 transition hover:scale-105 active:scale-95 lg:flex',
          isOpen && 'pointer-events-none opacity-0',
        )}
      >
        <Sparkles className="size-4" aria-hidden /> {t('Ask Tutor')}
      </button>}

      {/* The clipping layer keeps the closed drawer, parked off-screen, from widening the page on phones. */}
      <div className={clsx('fixed inset-0 z-50 overflow-hidden', !isOpen && 'pointer-events-none')}>
      <div className={clsx('absolute inset-0 bg-slate-950/30 backdrop-blur-[1px] transition-opacity duration-300', isOpen ? 'opacity-100' : 'opacity-0')} onClick={() => setOpen(false)} aria-hidden />
      <aside
        className={clsx(
          'absolute inset-y-0 right-0 flex w-full max-w-md flex-col border-l border-line bg-surface shadow-pop transition-[transform,visibility] duration-300 ease-out',
          isOpen ? 'pointer-events-auto visible translate-x-0' : 'invisible translate-x-full',
        )}
        aria-hidden={!isOpen}
        aria-label={t('AI tutor')}
        onKeyDown={(e) => { if (e.key === 'Escape') setOpen(false) }}
      >
        <header className="flex items-center justify-between gap-3 border-b border-line px-5 pb-4 pt-[max(1rem,env(safe-area-inset-top))]">
          <div className="flex min-w-0 items-center gap-3">
            <span className="grid size-10 shrink-0 place-items-center rounded-2xl bg-gradient-to-br from-brand-500 to-violet-600 text-white shadow-md shadow-brand-600/25">
              <Bot className="size-5" />
            </span>
            <div className="min-w-0">
              <p className="font-semibold">{ctx.class_help ? 'Ask Gemini' : t('Predictara Tutor')}</p>
              <p className="truncate text-xs text-muted">{topic ? t('About: {topic}', { topic }) : t('Ask anything about your topics')}</p>
            </div>
          </div>
          <button onClick={() => setOpen(false)} className="grid size-10 shrink-0 place-items-center rounded-full text-muted transition hover:bg-surface-3 hover:text-ink" aria-label={t('Close tutor')}>
            <X className="size-5" />
          </button>
        </header>

        <div className="flex-1 space-y-4 overflow-y-auto overscroll-contain px-5 py-5" aria-live="polite">
          {messages.length === 0 && (
            <div className="rounded-2xl bg-gradient-to-br from-brand-50 to-violet-50 p-4 text-sm ring-1 ring-inset ring-brand-500/10 dark:from-brand-500/15 dark:to-violet-500/10">
              <p className="font-semibold">{ctx.class_help ? 'How can I help with your class?' : t("Hi! I'm your study buddy. 👋")}</p>
              <p className="mt-1 leading-relaxed text-muted">
                {ctx.class_help
                  ? 'Ask about class setup or teaching ideas. I can give advice only. Leave out student names and personal details.'
                  : t("I give hints during tests and full explanations once you've answered. Try one of these:")}
              </p>
              <div className="mt-3 flex flex-wrap gap-2">
                {suggestions(ctx, inTest).map((s) => (
                  <button key={s} onClick={() => send(t(s))} className="min-h-9 rounded-full border border-line-strong bg-surface px-3.5 py-1.5 text-xs font-medium transition hover:border-brand-500 hover:text-brand-700 dark:hover:text-brand-200">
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
                  'max-w-[85%] rounded-2xl px-4 py-2.5 text-sm leading-relaxed',
                  m.role === 'student' ? 'rounded-br-md bg-brand-600 text-white' : 'rounded-bl-md bg-surface-3',
                )}
              >
                {m.role === 'tutor' ? <Markdown>{m.content}</Markdown> : m.content}
                {m.source && <p className="mt-1 text-[11px] font-medium text-muted">
                  {m.source === 'gemini' ? 'Gemini' : m.source === 'saved' ? t('Saved solution') : t('Offline help')}
                </p>}
              </div>
            </div>
          ))}
          {busy && (
            <div className="flex w-fit gap-1 rounded-2xl rounded-bl-md bg-surface-3 px-4 py-3" aria-label={t('Tutor is typing')}>
              {[0, 1, 2].map((i) => (
                <span key={i} className="size-2 animate-bounce rounded-full bg-brand-400" style={{ animationDelay: `${i * 120}ms` }} />
              ))}
            </div>
          )}
          <div ref={endRef} />
        </div>

        <form onSubmit={onSubmit} className="flex gap-2 border-t border-line p-4 pb-[max(1rem,env(safe-area-inset-bottom))]">
          <input
            value={input}
            onChange={(e) => setInput(e.target.value)}
            maxLength={1000}
            placeholder={t('Ask a question…')}
            className="min-h-11 flex-1 rounded-xl border border-line-strong bg-surface px-3.5 text-base outline-none transition placeholder:text-subtle focus:border-brand-500 focus:ring-4 focus:ring-brand-500/15 sm:text-sm"
            aria-label={t('Message')}
          />
          <button type="submit" disabled={busy || !input.trim()} className="grid size-11 shrink-0 place-items-center rounded-xl bg-brand-600 text-white shadow-sm transition hover:bg-brand-700 disabled:opacity-50" aria-label={t('Send')}>
            <Send className="size-4" />
          </button>
        </form>
      </aside>
      </div>
    </TutorContext.Provider>
  )
}
