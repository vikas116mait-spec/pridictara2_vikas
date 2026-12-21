import clsx from 'clsx'
import { useCallback, useEffect, useMemo, useState, type ReactNode } from 'react'
import { useAuth } from '../lib/auth'
import { applyLanguage, LANG_KEY, LanguageContext, storedLang, tr, useT, type Lang, type Vars } from '../lib/i18n'

export default function LanguageProvider({ children }: { children: ReactNode }) {
  const { user } = useAuth()
  const [chosen, setChosen] = useState<Lang>(storedLang)
  const canChoose = !user || user.role === 'STUDENT' || user.role === 'PARENT'
  const lang: Lang = canChoose ? chosen : 'en'
  applyLanguage(lang)
  useEffect(() => { document.documentElement.lang = lang }, [lang])
  const setLang = useCallback((l: Lang) => { localStorage.setItem(LANG_KEY, l); setChosen(l) }, [])
  // A new t for each language, so every component using it re-renders with the new text.
  const value = useMemo(() => ({ lang, chosen, canChoose, setLang, t: (key: string, vars?: Vars) => tr(key, vars) }), [lang, chosen, canChoose, setLang])
  return <LanguageContext.Provider value={value}>{children}</LanguageContext.Provider>
}

/** English | हिंदी switch, shown on the sign-in pages and in the student and parent menu. */
export function LanguageToggle({ className, onDark }: { className?: string; onDark?: boolean }) {
  const { chosen, setLang, canChoose } = useT()
  if (!canChoose) return null
  return (
    <div className={clsx('inline-flex rounded-xl border p-0.5 text-sm', onDark ? 'border-white/30' : 'border-black/10 dark:border-white/15', className)} role="group" aria-label="Language / भाषा">
      {([['en', 'English'], ['hi', 'हिंदी']] as const).map(([l, label]) => (
        <button key={l} type="button" lang={l} onClick={() => setLang(l)} aria-pressed={chosen === l}
          className={clsx('rounded-lg px-3 py-1 font-medium transition', chosen === l ? 'bg-brand-600 text-white' : onDark ? 'text-white/85 hover:bg-white/10' : 'text-[var(--text-secondary)] hover:bg-black/[0.04] dark:hover:bg-white/[0.06]')}>
          {label}
        </button>
      ))}
    </div>
  )
}
