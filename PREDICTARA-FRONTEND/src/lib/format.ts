export const pct = (v: number | null | undefined, digits = 0) =>
  v === null || v === undefined ? '—' : `${(v * 100).toFixed(digits)}%`

export const humanize = (id: string) =>
  id.replace(/[_-]+/g, ' ').replace(/\b\w/g, (c) => c.toUpperCase())

export function dateShort(iso: string | null | undefined) {
  if (!iso) return '—'
  return new Date(iso).toLocaleDateString(undefined, { day: 'numeric', month: 'short' })
}

export function dateTime(iso: string | null | undefined) {
  if (!iso) return '—'
  return new Date(iso).toLocaleString(undefined, { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' })
}

export function timeAgo(iso: string | null | undefined) {
  if (!iso) return '—'
  const s = (Date.now() - new Date(iso).getTime()) / 1000
  if (s < 60) return 'just now'
  if (s < 3600) return `${Math.floor(s / 60)}m ago`
  if (s < 86400) return `${Math.floor(s / 3600)}h ago`
  return `${Math.floor(s / 86400)}d ago`
}

export const duration = (seconds: number) => {
  const m = Math.floor(seconds / 60)
  const s = seconds % 60
  return `${m}:${String(s).padStart(2, '0')}`
}

export function greeting() {
  const h = new Date().getHours()
  return h < 12 ? 'Good morning' : h < 17 ? 'Good afternoon' : 'Good evening'
}

export const ERROR_LABELS: Record<string, string> = {
  CALCULATION_ARITHMETIC: 'Calculation slip',
  FORMULA_CONFUSION: 'Formula confusion',
  PREREQUISITE_CONCEPT_GAP: 'Prerequisite gap',
  MISCONCEPTION_REPRESENTATION: 'Misconception',
  IMPULSIVE_GUESS: 'Impulsive guess',
  CONCEPTUAL_MISCONCEPTION: 'Misconception',
}
