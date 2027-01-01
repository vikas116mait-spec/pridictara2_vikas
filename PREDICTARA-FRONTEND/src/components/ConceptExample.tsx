import { useState } from 'react'
import { useT } from '../lib/i18n'
import { Button } from './ui'

/** Short practice demonstrations, keyed by the same CIG identifiers as the lesson. */
export function ConceptExample({ concept }: { concept: string }) {
  const { t } = useT()
  const [changed, setChanged] = useState(false)
  const [parts, setParts] = useState(2)
  const box = 'mt-4 space-y-3 rounded-xl border border-line bg-surface-2 p-4 text-sm'
  if (concept === 'FRC-02' || concept === 'FRC-09') {
    return <figure className={box}>
      <figcaption>{t('How much of the chocolate bar is left?')}</figcaption>
      {[1, 2].map(scale => <div key={scale} className="flex items-center gap-3">
        <div className="flex h-9 flex-1 gap-1" aria-hidden="true">
          {Array.from({ length: 4 * scale }, (_, i) =>
            <span key={i} className={'flex-1 rounded border border-line ' + (i < parts * scale ? 'bg-brand-500' : 'bg-surface')} />)}
        </div>
        <strong className="w-9 tabular">{parts * scale}/{4 * scale}</strong>
      </div>)}
      <label className="block">{t('Slide to change the number of pieces.')}
        <input type="range" min="0" max="4" value={parts} className="mt-2 w-full" onChange={e => setParts(Number(e.target.value))} />
      </label>
      <p aria-live="polite">{parts}/4 = {2 * parts}/8. {t('Cutting every piece in half keeps the amount the same.')}</p>
    </figure>
  }
  if (concept === 'MAG6-04' || concept === 'MAG6-02') {
    const end = (north: boolean) => <span className={'flex-1 py-2 text-center font-bold text-white ' + (north ? 'bg-red-700' : 'bg-blue-700')}>{north ? 'N' : 'S'}</span>
    return <figure className={box}>
      <figcaption>{t('Two bar magnets face each other. What happens if you turn one around?')}</figcaption>
      <div className="flex items-center gap-2">
        <div className="flex flex-1 overflow-hidden rounded">{end(true)}{end(false)}</div>
        <strong className="text-xl" aria-hidden="true">{changed ? '← →' : '→ ←'}</strong>
        <div className="flex flex-1 overflow-hidden rounded">{end(!changed)}{end(changed)}</div>
      </div>
      <p aria-live="polite">{changed ? t('Like poles repel.') : t('Opposite poles attract.')}</p>
      <Button size="sm" variant="soft" onClick={() => setChanged(!changed)}>{t('Turn the second magnet')}</Button>
    </figure>
  }
  if (concept === 'PAT-01' || concept === 'PAT-02') {
    return <figure className={box}>
      <figcaption>{t('What comes next on this border?')}</figcaption>
      <div className="flex flex-wrap gap-2 text-lg text-brand-700 dark:text-brand-300" aria-live="polite">
        {['●', '▲', '■', '●', '▲', '■', '●', changed ? '▲' : '?'].map((shape, i) =>
          <span className="grid size-8 place-items-center rounded-lg bg-surface ring-1 ring-line" key={i}>{shape}</span>)}
      </div>
      {changed && <p>{t('The same three shapes repeat. After each circle comes a triangle.')}</p>}
      <Button variant="soft" size="sm" onClick={() => setChanged(!changed)}>{changed ? t('Try again') : t('Show the next shape')}</Button>
    </figure>
  }
  return null
}
