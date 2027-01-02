import { CalendarClock } from 'lucide-react'
import { useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { post } from '../lib/api'
import { useApi } from '../lib/hooks'
import { useT } from '../lib/i18n'
import type { PublicQuestion, Retention } from '../lib/types'
import { Alert, Button, Card, CardHeader } from './ui'

export function RetentionHome() {
  const {data} = useApi<Retention[]>('/retention', true)
  if (!data?.length) return null
  return <div className="mb-4"><RetentionList items={data} canStart /></div>
}

type Paper = { session_id: string; questions: PublicQuestion[]; subject: string; grade: number; retention_day: number }
export function RetentionList({items, canStart, reportId}: {items: Retention[]; canStart: boolean; reportId?: string}) {
  const {t} = useT()
  const navigate = useNavigate()
  const [busy, setBusy] = useState('')
  const [error, setError] = useState('')
  const [all, setAll] = useState(false)
  async function begin(item: Retention) {
    if (busy) return
    setBusy(item.id)
    setError('')
    try {
      const paper = await post<Paper>('/retention/' + item.id + '/start')
      const key = 'classic:' + paper.session_id
      if (!sessionStorage.getItem(key)) sessionStorage.setItem(key, JSON.stringify(paper))
      navigate('/test/classic/' + paper.session_id)
    } catch (e) { setError(e instanceof Error ? e.message : 'Please try again.') }
    finally { setBusy('') }
  }
  const date = (s: string) => new Date(s).toLocaleDateString(undefined, {day: 'numeric', month: 'short', year: 'numeric'})
  return <Card>
    <CardHeader icon={CalendarClock} title={t('Memory checks')} subtitle={t('Try fresh questions on the same topics after 7, 15 and 30 days.')} />
    <div className="divide-y divide-line px-5 pb-4 text-sm">
      {(all ? items : items.slice(0, 3)).map(item => {
        const comparison = item.comparison
        const link = reportId === item.result_id ? item.source_id : item.result_id
        return <div key={item.id} className="flex flex-wrap items-center justify-between gap-3 py-3">
          <div className="min-w-0 space-y-1">
            <p className="font-semibold">{t('Day {n} memory check', {n: item.day})} · {date(item.due_at)}</p>
            {item.tested_at && <Link className="block text-brand-700 underline dark:text-brand-300" to={'/report/' + item.source_id}>{item.subject} · {date(item.tested_at)}</Link>}
            {comparison && <>
              <p>{t('Completed after {n} days', {n: comparison.elapsed_days})}</p>
              {comparison.matched ? <p>{t('Matched questions')} · {comparison.matched} · {comparison.before}% → {comparison.after}%</p>
                : <p>{t('No comparable independent answers yet.')}</p>}
              <p className="text-xs text-muted">{t('Only independent answers on the same topic, skill and difficulty are compared.')}</p>
            </>}
          </div>
          {item.status === 'due' && canStart ? <Button size="sm" loading={busy === item.id} disabled={!!busy} onClick={() => begin(item)}>{t('Start check')}</Button>
            : <span className="text-muted">{t(({completed:'Completed', due:'Due now', missed:'Missed', upcoming:'Upcoming'})[item.status])}</span>}
          {link && <Link className="font-semibold underline" to={'/report/' + link}>{t('View report')}</Link>}
        </div>
      })}
      {items.length > 3 && <button type="button" className="min-h-11 font-semibold underline" onClick={() => setAll(!all)}>{t(all ? 'Show less' : 'Show all')} ({items.length})</button>}
      {error && <Alert tone="error">{error}</Alert>}
    </div>
  </Card>
}
