import { useState } from 'react'
import { Link } from 'react-router-dom'
import { Grid3X3 } from 'lucide-react'
import { useT } from '../lib/i18n'
import { skillTips } from '../lib/skillTips'
import type { LearningHistory, SkillRecord } from '../lib/types'
import { Card, CardHeader } from './ui'

const names = ['Remember','Understand','Apply','Analyse','Evaluate','Create']
const bands = {none:'No confirmed evidence', limited:'Limited', medium:'Medium', high:'High'}
const style = (cell: SkillRecord) => {
  if (!cell.possible) return 'bg-surface-2 text-muted'
  if (cell.n < 3) return 'bg-slate-200 text-slate-800 dark:bg-slate-700 dark:text-slate-100'
  const value = cell.earned / cell.possible
  if (value >= .8) return 'bg-emerald-100 text-emerald-900 dark:bg-emerald-900 dark:text-emerald-100'
  if (value >= .6) return 'bg-sky-100 text-sky-900 dark:bg-sky-900 dark:text-sky-100'
  return 'bg-amber-100 text-amber-900 dark:bg-amber-900 dark:text-amber-100'
}

export function LearningMap({history, isOwner}: {history: LearningHistory; isOwner: boolean}) {
  const { t } = useT()
  const [focus, setFocus] = useState({row: 0, name: 'Remember'})
  if (!history.tests) return null
  const rows = [{id:'all',name:t('All chapters'),cells:history.skills},...history.chapters]
  const selected = rows[focus.row] ?? rows[0]
  const record = selected.cells[focus.name.toLowerCase()]
  const label = (cell: SkillRecord) => cell.possible ? cell.earned + '/' + cell.possible : cell.raw_possible ? cell.raw_earned + '/' + cell.raw_possible + '*' : '—'
  return <Card className="min-w-0">
    <CardHeader icon={Grid3X3} title={t('Skills by chapter')} subtitle={t('Across {n} recent tests in this grade and subject', {n:history.tests})} />
    <div className="min-w-0 space-y-4 px-4 pb-5 sm:px-6">
      <p className="text-xs text-muted">{t('Select a cell to see the evidence. Scroll sideways for all six skills.')}</p>
      <div className="max-w-full overflow-x-auto" tabIndex={0} role="region" aria-label={t('Skills by chapter')}>
        <table className="w-full border-separate border-spacing-1 text-sm">
          <thead><tr><th scope="col" className="sticky left-0 bg-surface pr-2 text-left">{t('Chapter')}</th>
            {names.map(name => <th scope="col" key={name} className="px-2 py-2 text-xs">{t(name)}</th>)}</tr></thead>
          <tbody>{rows.map((row,index) => <tr key={row.id}>
            <th scope="row" className="sticky left-0 z-10 min-w-24 max-w-36 break-words bg-surface pr-2 text-left text-xs font-semibold">{row.name || row.id}</th>
            {names.map(name => {
              const cell = row.cells[name.toLowerCase()]
              return <td key={name}><button type="button" onClick={() => setFocus({name,row:index})}
                aria-label={[row.name || row.id,t(name),label(cell),t(bands[cell.confidence])].join(' · ')}
                aria-pressed={focus.row === index && focus.name === name}
                className={'min-h-12 w-full min-w-20 rounded-lg px-2 text-xs font-semibold tabular aria-pressed:ring-2 aria-pressed:ring-inset aria-pressed:ring-brand-500 ' + style(cell)}>
                <span className="block">{label(cell)}</span>
                {cell.n > 0 && <span className="font-medium">{t(bands[cell.confidence])}</span>}
              </button></td>
            })}
          </tr>)}</tbody>
        </table>
      </div>
      {rows.some(row => Object.values(row.cells).some(c => !c.n && c.raw_possible)) &&
        <p className="text-xs text-muted">{t('* Raw results only. These answers do not count towards confidence.')}</p>}
      <div aria-live="polite" className="space-y-1 rounded-xl border border-line bg-surface-2 p-3 text-sm">
        <p className="font-semibold">{selected.name || selected.id} · {t(focus.name)}</p>
        <p>{t('Confidence')} · {t(bands[record.confidence])}</p>
        <p>{t('{n} distinct tasks from {tests} tests', {n:record.n, tests:record.sessions})} · {t('Provisional tags')} · {record.provisional}</p>
        <p>{t('Excluded from confidence')} · {record.observed - record.n}</p>
        <p className="text-xs text-muted">{t('Confidence reflects the amount of independent evidence, separate from marks. Repeated questions count once.')}</p>
      </div>
      <details className="text-xs leading-relaxed text-muted">
        <summary className="cursor-pointer font-semibold">{t('How to read the map')}</summary>
        <p className="mt-2">{t('Limited means 1–2 tasks. Medium starts at 3. High requires at least 6 tasks across 2 or more tests.')}</p>
        <p>{t('Scores use teacher-confirmed questions answered independently. Create uses teacher rubric points. A dash means no result.')}</p>
        <p>{t('With enough evidence, green means 80% or higher, blue means 60–79% and amber means below 60%.')}</p>
      </details>
      <div className="border-t border-line pt-4">
        <h3 className="font-bold">{t('Personal practice plan')}</h3>
        {history.plan.length ? <ol className="divide-y divide-line">{history.plan.map((entry,i) =>
          <li key={entry.skill} className="flex flex-wrap items-center justify-between gap-3 py-3 text-sm">
            <div className="min-w-0 flex-1 basis-60">
              <p className="font-semibold">{i+1}. {entry.name || t('Written work')} · {t(entry.skill[0].toUpperCase()+entry.skill.slice(1))}</p>
              <p className="my-1">{t(skillTips[entry.skill])}</p>
              <p className="text-xs text-muted">{entry.supported ? t('Based on confirmed evidence') : t('Review this example before drawing conclusions.')}</p>
            </div>
            {isOwner && entry.concept_id ? <Link className="font-semibold text-brand-700 underline dark:text-brand-300" to={'/practice?concept=' + encodeURIComponent(entry.concept_id)}>{t('Practice')}</Link>
              : <Link className="font-semibold underline" to={'/report/' + entry.report_id + (entry.skill === 'create' ? '#create' : '')}>{t('View report')}</Link>}
          </li>)}</ol> : <p className="mt-2 text-sm text-muted">{t('No missed topics to revisit yet. Try another skill check to build evidence.')}</p>}
      </div>
    </div>
  </Card>
}
