import { skillTips } from '../lib/skillTips'
import { useState } from 'react'
import { Link } from 'react-router-dom'
import type { CognitiveProfile } from '../lib/types'
import { useT } from '../lib/i18n'

const steps = [
  ['create', 'Create', '#9a3412'],
  ['evaluate', 'Evaluate', '#854d0e'],
  ['analyse', 'Analyse', '#166534'],
  ['apply', 'Apply', '#0e7490'],
  ['understand', 'Understand', '#1e40af'],
  ['remember', 'Remember', '#6b21a8'],
] as const

const statusLabels = {
  limited: 'More evidence needed', strong: 'Strong on this test',
  developing: 'Developing', practice: 'Practise next',
}

export function BloomStaircase({profile: p, isOwner}: { profile: Partial<CognitiveProfile>; isOwner: boolean }) {
  const { t } = useT()
  const [scope, setScope] = useState('test')
  const [skill, setSkill] = useState(p.bloom_evidence?.find(x => x.status === 'practice')?.key ?? p.bloom?.[0]?.key ?? 'remember')
  const chapter = p.bloom_chapters?.find(x => x.id === scope)
  const subject = scope === 'subject' ? p.bloom_subject : undefined
  const rows = subject?.bloom ?? chapter?.bloom ?? p.bloom ?? []
  const evidence = subject ? undefined : chapter?.evidence ?? p.bloom_evidence
  const detail = evidence?.find(x => x.key === skill)
  const written = subject ? undefined : chapter ? chapter.written_status : p.written_status
  const trend = (p.history ?? []).flatMap(point => {
    const result = point.bloom?.find(x => x.key === skill)
    return result && result.total > 0 ? [{...point, ...result}] : []
  })
  const provisional = evidence?.reduce((n, x) => n + x.provisional, 0) ?? p.bloom_provisional
  return <div className="mt-3 min-w-0 space-y-3">
    <label className="block text-xs font-semibold">{t('View results for')}
      <select value={scope} onChange={e => setScope(e.target.value)}
        className="mt-1 block min-h-11 w-full min-w-0 truncate rounded-xl border border-line-strong bg-surface px-3 text-sm">
        <option value="test">{t('This test')}</option>
        {p.bloom_chapters?.map(ch => <option key={ch.id} value={ch.id}>{ch.name}</option>)}
        {p.bloom_subject && <option value="subject">{p.bloom_subject.name} · {t('Recent tests')} ({p.bloom_subject.tests})</option>}
      </select>
    </label>
    <p className="text-xs leading-relaxed text-muted">{t('Select a step to see the evidence. The numbers show performance. Step width shows the skill level.')}</p>
    <div className="space-y-1.5" role="group" aria-label={t('Bloom’s taxonomy')}>
      {steps.map(([key, name, colour], index) => {
        const score = rows.find(x => x.key === key)
        const waiting = key === 'create' && written && written !== 'marked'
        return <button key={key} type="button" aria-pressed={skill === key}
          onClick={() => setSkill(key)} style={{ backgroundColor: colour, width: (100 - (5 - index) * 3.5) + '%' }}
          className="ml-auto flex min-h-12 flex-wrap items-center justify-between gap-x-2 rounded-lg px-3 py-2 text-left text-sm text-white aria-pressed:ring-2 aria-pressed:ring-ink aria-pressed:ring-offset-2 focus-visible:outline-2">
          <span className="font-bold">{t(name)}</span>
          <span className="text-xs font-semibold tabular">{score && score.total > 0
            ? score.right + '/' + score.total + (key === 'create' ? ' · ' + t('Rubric') : ' · ' + Math.round(score.right / score.total * 100) + '%')
            : waiting ? t(written === 'submitted' ? 'Awaiting review' : 'Awaiting answer') : t('Not assessed')}</span>
        </button>
      })}
    </div>
    <div aria-live="polite" className="space-y-2 rounded-xl border border-line bg-surface p-3 text-sm">
      <p className="font-bold">{t(steps.find(x => x[0] === skill)?.[1] ?? skill)}
        {detail && ' · ' + t(statusLabels[detail.status])}</p>
      <p>{t(skillTips[skill])}</p>
      {detail && <p className="text-xs leading-relaxed text-muted">
        {t('Independent answers with teacher-confirmed tags')} · {detail.total ? detail.right + '/' + detail.total : '—'}
        {detail.status === 'limited' && ' · ' + t('At least 3 distinct, independently answered questions with confirmed tags are needed for feedback.')}
      </p>}
      {isOwner && detail?.review_topic && <Link className="block py-2 font-semibold text-brand-700 underline dark:text-brand-300"
        to={'/practice?concept=' + encodeURIComponent(detail.review_topic.id)}>
        {t('Practise a topic you missed')} · {detail.review_topic.name || detail.review_topic.id}
      </Link>}
      {detail?.concept_id && <p className="font-medium">{detail.concept_name ?? detail.concept_id}
        {isOwner && <Link className="ml-2 inline-block py-2 font-semibold text-brand-700 underline dark:text-brand-300"
          to={'/practice?concept=' + encodeURIComponent(detail.concept_id)}>{t('Practice')}</Link>}
      </p>}
      {skill === 'create' && written && <a href="#create" className="block font-semibold underline">{t('Create · Written task')}</a>}
      {scope === 'test' && trend.length > 1 && trend.some(x => x.is_current) && <div>
        <p className="mb-2 text-xs font-semibold">{t('Same topics over time')} · {t('Raw scores')}</p>
        <ol className="flex flex-wrap gap-2">{trend.map(x =>
          <li key={x.report_id} className="rounded-lg bg-surface-2 px-2 py-1 text-xs tabular">
            <span className="block text-muted">{x.date?.slice(0,10)}</span>
            <strong>{x.right}/{x.total}</strong>
          </li>)}</ol>
      </div>}
    </div>
    {subject ? <p className="text-xs text-muted">{t('Recent tests in this grade and subject. Totals may include provisional tags and repeat questions.')}</p>
      : !!provisional && <p className="text-xs font-medium">{t('Questions with a provisional skill tag')} · {provisional}</p>}
    <p className="text-xs text-muted">{t('Each question counts toward one thinking skill, separately from difficulty.')}</p>
  </div>
}
