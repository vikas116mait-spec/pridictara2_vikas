import { useT } from '../lib/i18n'
import type { Chapter } from '../lib/types'

export type Coverage = 'one' | 'chapters' | 'subject'

export function ChapterScope({ chapters, value, selected, onChange }: {
  chapters: Chapter[]
  value: Coverage
  selected: string[]
  onChange: (value: Coverage, ids: string[]) => void
}) {
  const { t } = useT()
  const current = chapters.filter(c => !c.name.endsWith('(old book)'))
  const book = current.length ? current : chapters
  if (chapters.length < 2 && value === 'one') return null
  return <fieldset className="space-y-2">
    <legend className="text-sm font-semibold">{t('Chapters to include')}</legend>
    <div className="grid grid-cols-3 gap-1 rounded-xl bg-surface-2 p-1">
      {([['one', 'One chapter'], ['chapters', 'Choose chapters'], ['subject', 'All chapters']] as const).map(([id, label]) =>
        <button key={id} type="button" aria-pressed={id === value} disabled={id === 'subject' && (book.length > 20 || book.length < 2)}
          className="min-h-11 rounded-lg px-1 py-2 text-sm font-medium text-muted transition aria-pressed:bg-surface aria-pressed:text-ink aria-pressed:shadow-sm disabled:opacity-40"
          onClick={() => onChange(id, id === 'subject' ? book.map(c => c.id) : id === 'one' ? [] : selected)}>
          {t(label)}
        </button>)}
    </div>
    {value === 'subject' && book.length !== chapters.length && <p className="text-sm text-muted">{t('This includes the current book. Use Choose chapters for the old book.')}</p>}
    {book.length > 20 && <p className="text-sm text-muted">{t('Choose up to 20 chapters per test.')}</p>}
    {value === 'chapters' && <div className="max-h-60 overflow-auto rounded-xl border border-line p-2">
      {chapters.map(c => <label key={c.id} className="flex min-h-11 cursor-pointer items-center gap-3 rounded-lg px-2 text-sm hover:bg-surface-2">
        <input type="checkbox" checked={selected.includes(c.id)} disabled={selected.length >= 20 && !selected.includes(c.id)}
          onChange={e => onChange('chapters', e.target.checked ? [...selected, c.id] : selected.filter(v => v !== c.id))}
          className="size-4 shrink-0 accent-brand-600" />
        {t('Ch {n}: {name}', { n: c.number, name: c.name })}
      </label>)}
    </div>}
    {value !== 'one' && <p className="text-sm text-muted" aria-live="polite">{selected.length < 2 ? t('Select at least two chapters.')
      : t('{n} chapters · one test with results by chapter', { n: selected.length })}</p>}
  </fieldset>
}
