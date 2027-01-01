import clsx from 'clsx'
import { Brain, CircleHelp, Gauge, ListChecks, History, Lightbulb, RefreshCw, Target, TimerReset, TriangleAlert } from 'lucide-react'
import type { ReactNode } from 'react'
import { AccuracyTrend } from './charts'
import { Card, CardHeader, ProgressBar } from './ui'
import { pct } from '../lib/format'
import { useT } from '../lib/i18n'
import type { Measure, CognitiveProfile as Profile, Tally } from '../lib/types'

const BLOOM = Object.fromEntries(['Remember', 'Understand', 'Apply', 'Analyse', 'Evaluate', 'Create']
  .map(label => [label.toLowerCase(), { label }]))

const THINKING: Record<string, { label: string; hint: string }> = {
  prerequisite_understanding: { label: 'Building blocks', hint: 'Skills from earlier classes this chapter needs' },
  basic_understanding: { label: 'Remember and understand', hint: 'Knowing the facts, words and rules' },
  concept_application: { label: 'Apply', hint: 'Using a rule or idea to solve a problem' },
  conceptual_reasoning: { label: 'Choose the right reason', hint: 'Picked the correct explanation (not yet in their own words)' },
  higher_order_thinking: { label: 'Think deeper', hint: 'New or many-step problems' },
}

const MISTAKES: Record<string, { label: string; hint: string }> = {
  CALCULATION_ARITHMETIC: { label: 'Calculation slip', hint: 'The idea was right, but a step of working went wrong.' },
  FORMULA_CONFUSION: { label: 'Wrong rule', hint: 'Used a rule or formula that does not fit this question.' },
  PREREQUISITE_CONCEPT_GAP: { label: 'Gap from an earlier topic', hint: 'Something learned earlier is not secure yet.' },
  MISCONCEPTION_REPRESENTATION: { label: 'Mixed-up idea', hint: 'Holds an idea about the topic that is not quite right.' },
  CONCEPTUAL_MISCONCEPTION: { label: 'Mixed-up idea', hint: 'Holds an idea about the topic that is not quite right.' },
  IMPULSIVE_GUESS: { label: 'Possible guess', hint: 'Answered too fast to work it out (under a quarter of the expected time), or chose an option that comes from guessing.' },
}

/** What each measure means, and what its counts are: "{part} of {whole} ...". */
const MEASURES: Record<Measure['key'], { label: string; hint: string; counts: string }> = {
  effort: { label: 'Took time to read', hint: 'Answers given with enough time to read the question (a quarter of the expected time or more).', counts: '{part} of {whole} answers' },
  trying: { label: 'Right when taking time', hint: 'Correct responses among timed answers at or above the quarter-time threshold. At least three are needed.', counts: '{part} of {whole} right' },
  basics: { label: 'Basics', hint: 'Facts, words, rules and skills from earlier classes.', counts: '{part} of {whole} right' },
  reasoning: { label: 'Using and reasoning', hint: 'Applying a rule, choosing the right reason, many-step problems.', counts: '{part} of {whole} right' },
  harder: { label: 'Harder questions', hint: 'Hard and advanced questions.', counts: '{part} of {whole} right' },
  consistency: { label: 'Steady pattern', hint: 'Easier questions right before harder ones. Low means patchy: gaps in the basics or guessing.', counts: '{part} of {whole} pairs steady' },
  self_correction: { label: 'Fixes own mistakes', hint: 'Changed answers that ended up right.', counts: '{part} of {whole} changes' },
  honesty: { label: 'Says when unsure', hint: 'Of the questions not known, how many were marked "I\'m not sure" instead of a confident wrong answer.', counts: '{part} of {whole}' },
}
const BAND: Record<NonNullable<Measure['band']>, { label: string; color: string }> = {
  strong: { label: 'Strong', color: 'var(--status-good)' },
  okay: { label: 'Getting there', color: 'var(--status-serious)' },
  low: { label: 'Needs attention', color: 'var(--status-critical)' },
}

function Measures({ items }: { items: Measure[] }) {
  const { t } = useT()
  return (
    <ul className="grid grid-cols-1 gap-x-6 gap-y-4 md:grid-cols-2">
      {items.map((m) => {
        const info = MEASURES[m.key]
        if (!info) return null
        const band = m.band ? BAND[m.band] : null
        return (
          <li key={m.key}>
            <div className="flex items-baseline justify-between gap-3 text-sm">
              <span className="font-medium">{t(info.label)}</span>
              {m.value == null
                ? <span className="text-xs text-muted">{t('Not enough answers yet')}</span>
                : <span className="tabular"><strong>{m.value}</strong><span className="text-muted">/100 · {t(band!.label)}</span></span>}
            </div>
            <ProgressBar value={(m.value ?? 0) / 100} color={band?.color ?? 'var(--text-secondary)'} className="mt-1" label={t(info.label)} />
            <p className="mt-0.5 text-xs text-muted">
              {t(info.hint)}{m.whole > 0 ? ` (${t(info.counts, { part: m.part, whole: m.whole })})` : ''}
            </p>
          </li>
        )
      })}
    </ul>
  )
}

const acc = (x: { right: number; total: number }) => (x.total ? x.right / x.total : 0)
const tone = (v: number) => (v >= 0.75 ? 'var(--status-good)' : v >= 0.5 ? 'var(--status-serious)' : 'var(--status-critical)')

/** Plain-language takeaways from the numbers. Neutral wording, so it reads right for the student, parents and teachers. */
const MAX_INSIGHTS = 5

export function profileInsights(p: Partial<Profile>, t: ReturnType<typeof useT>['t']): string[] {
  const out: [number, string][] = []
  const focus = (p.bloom ?? []).filter(x => x.total >= 2 && x.key !== 'create' && acc(x) < .6).sort((a,b) => acc(a)-acc(b))[0]
  const tips: Record<string,string> = {
    remember: 'Recall a key rule from memory, then check it.',
    understand: 'Explain the idea in your own words with a new example.',
    apply: 'Use this method in a new problem without hints.',
    analyse: 'Compare two solutions and find where they differ.',
    evaluate: 'Test a claim with an example and justify your decision.',
  }
  if (focus && tips[focus.key]) out.push([2, t(tips[focus.key])])
  const levels = (p.thinking ?? []).filter((l) => l.total >= 2 && l.key !== 'prerequisite_understanding')
  if (levels.length >= 2) {
    const best = [...levels].sort((a, b) => acc(b) - acc(a))[0]
    const weak = [...levels].sort((a, b) => acc(a) - acc(b))[0]
    // Only a clear leader and a clear last: a tie is not a "strongest".
    const unique = (x: Tally) => levels.filter((l) => acc(l) === acc(x)).length === 1
    if (unique(best) && unique(weak) && acc(best) - acc(weak) >= 0.25) out.push([6, t('Strongest at "{best}". Next to grow: "{weak}".', { best: t(THINKING[best.key]?.label ?? best.key), weak: t(THINKING[weak.key]?.label ?? weak.key) })])
  }
  const d = Object.fromEntries((p.difficulty ?? []).map((x) => [x.key, x]))
  const hardSet = [d.hard, d.advanced].filter(Boolean) as Tally[]
  const hard = hardSet.reduce((a, x) => ({ right: a.right + x.right, total: a.total + x.total }), { right: 0, total: 0 })
  if (d.easy && d.easy.total >= 2 && hard.total >= 2) {
    if (acc(d.easy) >= 0.75 && acc(hard) < 0.5) out.push([4, t('Sure of the easy questions; the harder ones need more practice.')])
    else if (acc(d.easy) < 0.5) out.push([2, t('Even the easy questions were hard this time: start with the basics of the topic.')])
    else if (acc(hard) >= 0.75) out.push([8, t('Handles hard questions well: ready for more challenge.')])
  }
  if (p.foundations && p.foundations.total >= 2 && acc(p.foundations) < 0.5) out.push([1, t('Building blocks from earlier classes need work first; they hold up the rest of the chapter.')])
  const s = p.speed
  if (s) {
    const answered = s.fluent + s.careful + s.hasty + s.stuck
    if (s.hasty >= 2) out.push([3, t('{n} wrong answers came very quickly. Slowing down and reading the question twice can help.', { n: s.hasty })])
    if (s.stuck >= 3) out.push([3, t('Spent a long time on {n} questions and still missed them: these show what to learn again.', { n: s.stuck })])
    if (s.careful >= 3 && s.careful > s.fluent) out.push([7, t('Gets answers right but takes extra time. Practice will build speed.')])
    else if (answered >= 5 && s.fluent / answered >= 0.6) out.push([9, t('Quick and accurate on most questions.')])
  }
  const hu = p.help
  if (hu?.unsure) out.push([4, t(hu.unsure === 1 ? 'Said "I\'m not sure" once instead of guessing: that shows exactly what to explain.' : 'Said "I\'m not sure" {n} times instead of guessing: those show exactly what to explain.', { n: hu.unsure })])
  if (hu && hu.hints >= 2) out.push([6, t('Used a hint on {n} questions. Next time, try each one alone first.', { n: hu.hints })])
  const c = p.self_check
  if (c?.to_correct) out.push([7, t(c.to_correct === 1 ? 'Checking work paid off: {n} answer was fixed.' : 'Checking work paid off: {n} answers were fixed.', { n: c.to_correct })])
  if (c?.to_incorrect) out.push([5, t(c.to_incorrect === 1 ? '{n} right answer was changed to a wrong one. When the working is checked, trust it.' : '{n} right answers were changed to wrong ones. When the working is checked, trust it.', { n: c.to_incorrect })])
  const f = p.focus
  if (f && f.first_half != null && f.second_half != null) {
    if (f.first_half - f.second_half >= 0.2) out.push([5, t('Scores dropped in the second half of the test. Short breaks may help keep focus.')])
    else if (f.second_half - f.first_half >= 0.2) out.push([8, t('Did better in the second half of the test.')])
  }
  const top = Object.entries(p.mistakes ?? {})[0]
  if (top && top[1] >= 2) {
    const why: Record<string, string> = {
      CALCULATION_ARITHMETIC: 'Most mistakes were calculation slips: the idea is known, the working needs care.',
      FORMULA_CONFUSION: 'Most mistakes came from using the wrong rule. Practise when each rule is used.',
      PREREQUISITE_CONCEPT_GAP: 'Most mistakes came from gaps in earlier topics.',
      MISCONCEPTION_REPRESENTATION: 'Most mistakes came from a mixed-up idea about the topic. The tutor or teacher can help untangle it.',
      IMPULSIVE_GUESS: 'Several wrong answers are the kind that come from not working the question out. Ask for the working on paper.',
    }
    if (why[top[0]]) out.push([5, t(why[top[0]])])
  }
  const m = Object.fromEntries((p.measures ?? []).map((x) => [x.key, x]))
  if (m.effort?.band === 'low' && m.trying?.value != null) {
    out.push([0, t('Of the answers that took at least a quarter of the expected time, {part} of {whole} were right.', { part: m.trying.part, whole: m.trying.whole })])
  }
  if (m.consistency?.band === 'low') out.push([3, t('Some harder questions were right while easier ones were wrong: patchy basics or guessing. A short talk through the easy ones will show which.')])
  const h = (p.history ?? []).filter((x) => x.accuracy != null)
  if (h.length >= 2) {
    const diff = Math.round(((h[h.length - 1].accuracy ?? 0) - (h[h.length - 2].accuracy ?? 0)) * 100)
    if (diff >= 5) out.push([4, t('Up {n} points since the last comparable test.', { n: diff })])
    else if (diff <= -5) out.push([4, t('Down {n} points since the last comparable test.', { n: -diff })])
  }
  // The most useful first; five at most, so the list stays readable.
  return out.sort((a, b) => a[0] - b[0]).slice(0, MAX_INSIGHTS).map((x) => x[1])
}

function Bars({ items, labels }: { items: Tally[]; labels: Record<string, { label: string; hint?: string }> }) {
  const { t } = useT()
  return (
    <ul className="space-y-3">
      {items.map((x) => (
        <li key={x.key}>
          <div className="flex items-baseline justify-between gap-3 text-sm">
            <span className="font-medium">{t(labels[x.key]?.label ?? x.key)}</span>
            <span className="tabular text-muted">{t('{right} of {total}', { right: x.right, total: x.total })} · {pct(acc(x))}</span>
          </div>
          <ProgressBar value={acc(x)} color={tone(acc(x))} className="mt-1" label={t(labels[x.key]?.label ?? x.key)} />
          {labels[x.key]?.hint && <p className="mt-0.5 text-xs text-muted">{t(labels[x.key].hint!)}</p>}
        </li>
      ))}
    </ul>
  )
}

function Panel({ icon: Icon, title, children, className }: { icon: typeof Brain; title: string; children: ReactNode; className?: string }) {
  return (
    <div className={clsx('avoid-break rounded-2xl border border-line p-4', className)}>
      <p className="mb-3 flex items-center gap-2 text-sm font-semibold"><Icon className="size-4 text-brand-600 dark:text-brand-300" />{title}</p>
      {children}
    </div>
  )
}

function Tile({ value, label, sub, color }: { value: number; label: string; sub: string; color: string }) {
  return (
    <div className="rounded-xl bg-surface-2 p-3">
      <p className="text-2xl font-bold tabular" style={{ color }}>{value}</p>
      <p className="text-sm font-medium">{label}</p>
      <p className="text-xs text-muted">{sub}</p>
    </div>
  )
}

export function CognitiveProfile({ profile: p, isOwner }: { profile: Partial<Profile>; isOwner: boolean }) {
  const { t } = useT()
  if (!p || !p.speed) return null
  const insights = profileInsights(p, t)
  const DIFF: Record<string, { label: string }> = { easy: { label: 'Easy' }, medium: { label: 'Medium' }, hard: { label: 'Hard' }, advanced: { label: 'Advanced' } }
  const mistakes = Object.entries(p.mistakes ?? {})
  const totalMistakes = mistakes.reduce((a, [, n]) => a + n, 0)
  const history = (p.history ?? []).filter((h) => h.accuracy != null)
  const c = p.self_check
  const f = p.focus
  return (
    <Card>
      <CardHeader icon={Brain} title={isOwner ? t('How you learn') : t('Learning profile')} subtitle={t('What the answers, timing and changes in this test show about thinking, not just the score')} />
      <div className="space-y-4 p-5 pt-4">
        {insights.length > 0 && (
          <div className="avoid-break rounded-2xl bg-brand-50 p-4 dark:bg-brand-500/10">
            <p className="mb-2 flex items-center gap-2 text-sm font-semibold"><Lightbulb className="size-4 text-amber-500" />{t('What this test shows')}</p>
            <ul className="list-disc space-y-1 pl-5 text-sm">{insights.map((s) => <li key={s}>{s}</li>)}</ul>
          </div>
        )}

        {(p.measures?.length ?? 0) > 0 && (
          <Panel icon={ListChecks} title={isOwner ? t('You on each measure') : t('Judged on each measure')}>
            <Measures items={p.measures!} />
            <p className="mt-3 text-xs text-muted">{t('Each measure is out of 100 and comes only from this test\'s answers and timing. Strong is 75 or more, getting there 50 or more.')}</p>
          </Panel>
        )}

        <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
          {(p.thinking?.length ?? 0) > 0 && <Panel icon={Brain} title={t('Thinking skills')}><Bars items={p.thinking!} labels={THINKING} /></Panel>}
          {(p.difficulty?.length ?? 0) > 0 && <Panel icon={Target} title={t('Easy to hard')}><Bars items={p.difficulty!} labels={DIFF} /></Panel>}
        </div>

        {!!p.bloom?.length && <Panel icon={Brain} title={t('Bloom’s taxonomy')}>
          <Bars items={p.bloom.filter(b => b.key !== 'create')} labels={BLOOM} />
          {p.bloom.filter(b => b.key === 'create').map(b => <p key={b.key} className="mt-3 text-sm">{t('Create')} · {b.right}/{b.total} · {t('Written work')}</p>)}
          {Object.entries(BLOOM).filter(([key]) => !p.bloom?.some(row => row.key === key)).map(([key, item]) =>
            <div key={key} className="mt-2 flex justify-between gap-3 text-sm text-muted"><span>{t(item.label)}</span><span>{t('Not assessed')}</span></div>)}
          {!!p.bloom_provisional && <p className="mt-3 text-xs font-medium">{t('Questions with a provisional skill tag')} · {p.bloom_provisional}</p>}
          <p className="mt-3 text-xs text-muted">{t('Each question counts toward one thinking skill, separately from difficulty.')}</p>
        </Panel>}

        <Panel icon={Gauge} title={t('Speed and accuracy')}>
          <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
            <Tile value={p.speed.fluent} label={t('Quick and right')} sub={t('Within the expected time')} color="var(--status-good)" />
            <Tile value={p.speed.careful} label={t('Longer, right')} sub={t('Over the expected time')} color="var(--series-1)" />
            <Tile value={p.speed.hasty} label={t('Very quick, wrong')} sub={t('Under a quarter of the expected time')} color="var(--status-serious)" />
            <Tile value={p.speed.stuck} label={t('Longer, wrong')} sub={t('A quarter of the expected time or more')} color="var(--status-critical)" />
          </div>
          <p className="mt-3 text-xs text-muted">{t('The expected time is set for each question from its difficulty (about 75 s easy, 110 s medium, 140 s hard). Timing shows speed only, not effort or intent.')}</p>
          {p.pace?.avg_seconds != null && p.pace.expected_seconds != null && (
            <p className="mt-3 text-sm text-muted">{t('Average time per question: {s}s (about {e}s expected).', { s: p.pace.avg_seconds, e: p.pace.expected_seconds })}</p>
          )}
        </Panel>

        <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
          {c && (
            <Panel icon={RefreshCw} title={t('Checking answers')}>
              {c.changed === 0 ? <p className="text-sm text-muted">{t('No answers were changed in this test.')}</p> : (
                <ul className="space-y-1.5 text-sm">
                  <li className="flex justify-between"><span>{t('Answers changed')}</span><strong className="tabular">{c.changed}</strong></li>
                  <li className="flex justify-between"><span>{t('Wrong → right')}</span><strong className="tabular text-[var(--status-good)]">{c.to_correct}</strong></li>
                  <li className="flex justify-between"><span>{t('Right → wrong')}</span><strong className="tabular text-[var(--status-critical)]">{c.to_incorrect}</strong></li>
                  <li className="flex justify-between"><span>{t('No difference')}</span><strong className="tabular">{c.no_effect}</strong></li>
                </ul>
              )}
            </Panel>
          )}
          <Panel icon={TimerReset} title={t('Focus through the test')}>
            {f && f.first_half != null && f.second_half != null ? (
              <div className="space-y-3">
                {[{ k: 'first', label: t('First half'), v: f.first_half, s: f.first_half_seconds }, { k: 'second', label: t('Second half'), v: f.second_half, s: f.second_half_seconds }].map((x) => (
                  <div key={x.k}>
                    <div className="flex justify-between text-sm"><span className="font-medium">{x.label}</span><span className="tabular text-muted">{pct(x.v)}{x.s != null ? ` · ${t('{s}s avg', { s: x.s })}` : ''}</span></div>
                    <ProgressBar value={x.v} color={tone(x.v)} className="mt-1" label={x.label} />
                  </div>
                ))}
              </div>
            ) : <p className="text-sm text-muted">{t('Too few questions to compare the start and the end of the test.')}</p>}
            {p.foundations && p.on_level && (
              <p className="mt-3 text-sm text-muted">{t('Building blocks: {a} of {b} right · This class level: {c} of {d} right', { a: p.foundations.right, b: p.foundations.total, c: p.on_level.right, d: p.on_level.total })}</p>
            )}
          </Panel>
        </div>

        {p.help && (p.help.hints > 0 || p.help.unsure > 0) && (
          <Panel icon={CircleHelp} title={t('Help used')}>
            <div className="grid grid-cols-3 gap-3">
              <Tile value={p.help.on_own} label={t('Right on their own')} sub={t('No hint')} color="var(--status-good)" />
              <Tile value={p.help.with_hint} label={t('Right with a hint')} sub={t(p.help.hints === 1 ? '1 hint in all' : '{n} hints in all', { n: p.help.hints })} color="var(--series-1)" />
              <Tile value={p.help.unsure} label={t('Not sure')} sub={t('Said so instead of guessing')} color="var(--status-serious)" />
            </div>
          </Panel>
        )}

        <Panel icon={TriangleAlert} title={t('Types of mistakes')}>
          {totalMistakes === 0 ? <p className="text-sm text-muted">{t('No mistakes to sort in this test.')}</p> : (
            <ul className="space-y-3">
              {mistakes.map(([k, n]) => (
                <li key={k}>
                  <div className="flex justify-between text-sm"><span className="font-medium">{t(MISTAKES[k]?.label ?? k)}</span><span className="tabular text-muted">{n}</span></div>
                  <ProgressBar value={n / totalMistakes} color="var(--status-serious)" className="mt-1" label={t(MISTAKES[k]?.label ?? k)} />
                  {MISTAKES[k] && <p className="mt-0.5 text-xs text-muted">{t(MISTAKES[k].hint)}</p>}
                </li>
              ))}
            </ul>
          )}
        </Panel>

        {history.length >= 2 && (
          <Panel icon={History} title={t('Progress on the same topics')}>
            <AccuracyTrend points={history.map((h) => ({ date: h.date ?? '', accuracy: h.accuracy }))} />
          </Panel>
        )}
      </div>
    </Card>
  )
}
