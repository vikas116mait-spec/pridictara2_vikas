import { createContext, useContext } from 'react'
import HI from '../locales/hi'
import { setApiLanguage } from './api'

/**
 * English / Hindi. Every piece of text is written in English in the code and wrapped in t('...'); in Hindi it
 * is looked up in src/locales/hi, and anything not translated yet simply stays English. {name} placeholders
 * are filled from the second argument: t('{n} of {total} done', { n: 2, total: 5 }).
 *
 * Students and parents can switch language; teacher and admin screens stay in English.
 */
export type Lang = 'en' | 'hi'
export type Vars = Record<string, string | number>

export const LANG_KEY = 'predictara-lang'
export const storedLang = (): Lang => (localStorage.getItem(LANG_KEY) === 'hi' ? 'hi' : 'en')

let current: Lang = 'en'
export const currentLang = () => current

/** Called by the provider while it renders, before any child renders or fetches. */
export function applyLanguage(lang: Lang) {
  current = lang
  setApiLanguage(lang)
}

/** Translation outside React components (formatting helpers). Inside components use useT().t. */
export function tr(key: string, vars?: Vars): string {
  const text = current === 'hi' ? (HI[key] ?? key) : key
  return vars ? text.replace(/\{(\w+)\}/g, (m, k: string) => (k in vars ? String(vars[k]) : m)) : text
}

export interface LanguageState {
  /** The language in use (always 'en' for staff). */
  lang: Lang
  /** What the person picked. */
  chosen: Lang
  canChoose: boolean
  setLang: (l: Lang) => void
  t: (key: string, vars?: Vars) => string
}

export const LanguageContext = createContext<LanguageState>({ lang: 'en', chosen: 'en', canChoose: true, setLang: () => undefined, t: tr })
export const useT = () => useContext(LanguageContext)
