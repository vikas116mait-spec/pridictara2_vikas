import { Table2, BarChart3 } from 'lucide-react'
import { useId, useState, useSyncExternalStore, type ReactNode } from 'react'
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  Line,
  LineChart,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts'
import { dateShort, pct } from '../lib/format'
import { useT } from '../lib/i18n'
import { Segmented } from './ui'

const AXIS_TICK = { fill: 'var(--text-secondary)', fontSize: 12 }

// Phones get a narrower label column on the horizontal bar charts, so the bars keep most of the width.
const NARROW = '(max-width: 639px)'
const subscribeNarrow = (cb: () => void) => {
  const m = window.matchMedia(NARROW)
  m.addEventListener('change', cb)
  return () => m.removeEventListener('change', cb)
}
function useNarrow() {
  return useSyncExternalStore(subscribeNarrow, () => window.matchMedia(NARROW).matches, () => false)
}
/** Width of the topic-name column, and the longest name shown in it before "…". */
function useLabelColumn() {
  const narrow = useNarrow()
  return narrow ? { width: 112, max: 16 } : { width: 170, max: 28 }
}
const clip = (s: string, max: number) => (s.length > max ? `${s.slice(0, max - 1)}…` : s)

// -------------------------------------------------------------
// Shared tooltip: value leads (strong), label follows; line keys, not boxes.
// -------------------------------------------------------------
interface TooltipProps {
  active?: boolean
  payload?: ReadonlyArray<{ dataKey?: unknown; value?: unknown; color?: string; name?: unknown; payload?: unknown }>
  label?: unknown
  valueFormatter?: (v: number) => string
  /** Gets the axis label and the hovered data row (use the row: shortened labels can repeat). */
  labelFormatter?: (l: unknown, row?: unknown) => ReactNode
}

function ChartTooltip({ active, payload, label, labelFormatter, valueFormatter }: TooltipProps) {
  if (!active || !payload?.length) return null
  return (
    <div className="rounded-xl border border-line-strong bg-surface px-3 py-2 text-xs shadow-lg">
      <p className="mb-1 text-muted">{labelFormatter ? labelFormatter(label, payload[0]?.payload) : String(label)}</p>
      {payload.map((p) => (
        <p key={String(p.dataKey)} className="flex items-center gap-2">
          <span className="inline-block h-0.5 w-3 rounded" style={{ background: p.color }} />
          <strong className="tabular text-sm text-ink">{valueFormatter ? valueFormatter(Number(p.value)) : String(p.value)}</strong>
          <span className="text-muted">{String(p.name ?? '')}</span>
        </p>
      ))}
    </div>
  )
}

/** Wraps a chart with a chart/table toggle so every value is reachable without hovering. */
export function ChartFrame({ chart, table, height = 260 }: { chart: ReactNode; table: ReactNode; height?: number }) {
  const { t } = useT()
  const [view, setView] = useState<'chart' | 'table'>('chart')
  return (
    <div>
      <div className="no-print mb-2 flex justify-end">
        <Segmented size="sm" value={view} onChange={setView} options={[{ value: 'chart', label: t('Chart'), icon: BarChart3 }, { value: 'table', label: t('Table'), icon: Table2 }]} />
      </div>
      {view === 'chart' ? <div style={{ height }}>{chart}</div> : <div className="max-h-[320px] overflow-auto rounded-xl border border-line">{table}</div>}
    </div>
  )
}

function SimpleTable({ head, rows }: { head: string[]; rows: (string | number)[][] }) {
  return (
    <table className="w-full text-sm">
      <thead className="sticky top-0 bg-surface-2">
        <tr className="border-b border-line-strong text-left text-xs text-muted">
          {head.map((h) => <th key={h} className="whitespace-nowrap px-3 py-2 font-semibold">{h}</th>)}
        </tr>
      </thead>
      <tbody className="tabular">
        {rows.map((r, i) => (
          <tr key={i} className="border-b border-line last:border-0">
            {r.map((c, j) => <td key={j} className="px-3 py-2">{c}</td>)}
          </tr>
        ))}
      </tbody>
    </table>
  )
}

// -------------------------------------------------------------
// Hero score ring (a single headline number, not a chart)
// -------------------------------------------------------------
export function ScoreRing({ value, size = 140, label }: { value: number; size?: number; label?: string }) {
  const r = size / 2 - 10
  const c = 2 * Math.PI * r
  const { t } = useT()
  // Each ring needs its own gradient id: a shared one breaks when the first copy on the page is hidden.
  const gradient = `ring-${useId().replace(/:/g, '')}`
  const v = Math.max(0, Math.min(1, value))
  return (
    <div className="relative grid place-items-center" style={{ width: size, height: size }} role="img" aria-label={`${label ?? t('Score')}: ${pct(v)}`}>
      <svg width={size} height={size} className="-rotate-90">
        <circle cx={size / 2} cy={size / 2} r={r} fill="none" stroke="var(--grid)" strokeWidth={10} />
        <circle
          cx={size / 2} cy={size / 2} r={r} fill="none" stroke={`url(#${gradient})`} strokeWidth={10} strokeLinecap="round"
          strokeDasharray={c} strokeDashoffset={c * (1 - v)} style={{ transition: 'stroke-dashoffset 1s ease-out' }}
        />
        <defs>
          <linearGradient id={gradient} x1="0" y1="0" x2="1" y2="1">
            <stop offset="0" stopColor="var(--series-1)" />
            <stop offset="1" stopColor="var(--series-7)" />
          </linearGradient>
        </defs>
      </svg>
      <div className="absolute text-center">
        <p className="text-3xl font-bold tracking-tight">{pct(v)}</p>
        {label && <p className="text-xs text-muted">{label}</p>}
      </div>
    </div>
  )
}

// -------------------------------------------------------------
// Accuracy over time (single series line, crosshair tooltip)
// -------------------------------------------------------------
export function AccuracyTrend({ points }: { points: { date: string; accuracy: number | null; is_reassessment?: boolean }[] }) {
  const { t } = useT()
  const data = points.filter((p) => p.accuracy !== null).map((p, i) => ({ ...p, idx: i + 1 }))
  return (
    <ChartFrame
      chart={
        <ResponsiveContainer>
          <LineChart data={data} margin={{ top: 10, right: 16, bottom: 0, left: -12 }}>
            <CartesianGrid stroke="var(--grid)" vertical={false} />
            <XAxis dataKey="idx" tick={AXIS_TICK} axisLine={{ stroke: 'var(--axis)' }} tickLine={false} tickFormatter={(v) => `#${v}`} />
            <YAxis domain={[0, 1]} tick={AXIS_TICK} axisLine={false} tickLine={false} tickFormatter={(v) => pct(v)} />
            <ReferenceLine y={0.75} stroke="var(--axis)" strokeDasharray="4 4" label={{ value: t('Mastery 75%'), position: 'insideTopRight', fill: 'var(--text-secondary)', fontSize: 11 }} />
            <Tooltip
              cursor={{ stroke: 'var(--axis)', strokeWidth: 1 }}
              content={(p) => (
                <ChartTooltip {...p} valueFormatter={(v) => pct(v)} labelFormatter={(l) => {
                  const d = data[Number(l) - 1]
                  return d ? `${t('Assessment #{n}', { n: String(l) })} · ${dateShort(d.date)}${d.is_reassessment ? ` · ${t('reassessment')}` : ''}` : ''
                }} />
              )}
            />
            <Line animationDuration={600} type="monotone" dataKey="accuracy" name={t('Accuracy')} stroke="var(--series-1)" strokeWidth={2} dot={{ r: 4, strokeWidth: 2, stroke: 'var(--surface-1)', fill: 'var(--series-1)' }} activeDot={{ r: 6 }} />
          </LineChart>
        </ResponsiveContainer>
      }
      table={<SimpleTable head={['#', t('Date'), t('Type'), t('Accuracy')]} rows={data.map((d) => [d.idx, dateShort(d.date), d.is_reassessment ? t('Reassessment') : t('Diagnostic'), pct(d.accuracy)])} />}
    />
  )
}

// -------------------------------------------------------------
// Concept mastery (single-measure horizontal bars + mastery threshold)
// -------------------------------------------------------------
export function MasteryBars({ items }: { items: { name: string; score: number; status?: string }[] }) {
  const { t } = useT()
  const col = useLabelColumn()
  const data = [...items].sort((a, b) => a.score - b.score).map((d) => ({ ...d, short: clip(d.name, col.max) }))
  const height = Math.max(160, data.length * 38 + 40)
  return (
    <ChartFrame
      height={height}
      chart={
        <ResponsiveContainer>
          <BarChart data={data} layout="vertical" margin={{ top: 4, right: 24, bottom: 0, left: 8 }} barCategoryGap={8}>
            <CartesianGrid stroke="var(--grid)" horizontal={false} />
            <XAxis type="number" domain={[0, 1]} tick={AXIS_TICK} axisLine={{ stroke: 'var(--axis)' }} tickLine={false} tickFormatter={(v) => pct(v)} />
            <YAxis type="category" dataKey="short" width={col.width} tick={AXIS_TICK} axisLine={false} tickLine={false} />
            <ReferenceLine x={0.75} stroke="var(--axis)" strokeDasharray="4 4" />
            <Tooltip cursor={{ fill: 'var(--grid)', opacity: 0.4 }} content={(p) => <ChartTooltip {...p} valueFormatter={(v) => pct(v)} labelFormatter={(l, row) => (row as { name?: string } | undefined)?.name ?? String(l)} />} />
            <Bar animationDuration={600} dataKey="score" name={t('Mastery')} fill="var(--series-1)" radius={[0, 4, 4, 0]} maxBarSize={22} />
          </BarChart>
        </ResponsiveContainer>
      }
      table={<SimpleTable head={[t('Topic'), t('Mastery'), t('Status')]} rows={data.map((d) => [d.name, pct(d.score), d.status ?? ''])} />}
    />
  )
}

// -------------------------------------------------------------
// Before / after impact (two series, legend + table)
// -------------------------------------------------------------
export function ImpactBars({ items }: { items: { concept_name: string; mastery_before: number; mastery_after: number }[] }) {
  const { t } = useT()
  const col = useLabelColumn()
  const data = items.map((d) => ({ name: clip(d.concept_name, col.max), full: d.concept_name, Before: d.mastery_before, After: d.mastery_after }))
  const height = Math.max(160, data.length * 56 + 40)
  return (
    <div>
      <div className="mb-1 flex gap-4 text-xs text-muted" aria-hidden>
        <span className="flex items-center gap-1.5"><span className="size-2.5 rounded-sm bg-[var(--series-1)]" /> {t('Before')}</span>
        <span className="flex items-center gap-1.5"><span className="size-2.5 rounded-sm bg-[var(--series-2)]" /> {t('After')}</span>
      </div>
      <ChartFrame
        height={height}
        chart={
          <ResponsiveContainer>
            <BarChart data={data} layout="vertical" margin={{ top: 4, right: 16, bottom: 0, left: 8 }} barGap={2} barCategoryGap={12}>
              <CartesianGrid stroke="var(--grid)" horizontal={false} />
              <XAxis type="number" domain={[0, 1]} tick={AXIS_TICK} axisLine={{ stroke: 'var(--axis)' }} tickLine={false} tickFormatter={(v) => pct(v)} />
              <YAxis type="category" dataKey="name" width={col.width} tick={AXIS_TICK} axisLine={false} tickLine={false} />
              <Tooltip cursor={{ fill: 'var(--grid)', opacity: 0.4 }} content={(p) => <ChartTooltip {...p} valueFormatter={(v) => pct(v)} labelFormatter={(l, row) => (row as { full?: string } | undefined)?.full ?? String(l)} />} />
              <Bar animationDuration={600} dataKey="Before" name={t('Before')} fill="var(--series-1)" radius={[0, 4, 4, 0]} maxBarSize={14} />
              <Bar animationDuration={600} dataKey="After" name={t('After')} fill="var(--series-2)" radius={[0, 4, 4, 0]} maxBarSize={14} />
            </BarChart>
          </ResponsiveContainer>
        }
        table={<SimpleTable head={[t('Topic'), t('Before'), t('After'), t('Change')]} rows={data.map((d) => [d.full, pct(d.Before), pct(d.After), t('{n} pts', { n: `${d.After >= d.Before ? '+' : ''}${Math.round((d.After - d.Before) * 100)}` })])} />}
      />
    </div>
  )
}

// -------------------------------------------------------------
// Weekly trends: two separate single-series charts (never a dual axis)
// -------------------------------------------------------------
export function WeeklyBars({ data, dataKey, name, color = 'var(--series-1)', format = (v: number) => String(v), domain }: {
  data: Record<string, unknown>[]; dataKey: string; name: string; color?: string; format?: (v: number) => string; domain?: [number, number]
}) {
  const { t } = useT()
  return (
    <ChartFrame
      height={200}
      chart={
        <ResponsiveContainer>
          <BarChart data={data} margin={{ top: 10, right: 8, bottom: 0, left: -16 }}>
            <CartesianGrid stroke="var(--grid)" vertical={false} />
            <XAxis dataKey="week_start" tick={AXIS_TICK} axisLine={{ stroke: 'var(--axis)' }} tickLine={false} tickFormatter={(v) => dateShort(v)} />
            <YAxis tick={AXIS_TICK} axisLine={false} tickLine={false} allowDecimals={Boolean(domain)} tickFormatter={format} domain={domain} />
            <Tooltip cursor={{ fill: 'var(--grid)', opacity: 0.4 }} content={(p) => <ChartTooltip {...p} valueFormatter={format} labelFormatter={(l) => t('Week of {date}', { date: dateShort(String(l)) })} />} />
            <Bar animationDuration={600} dataKey={dataKey} name={name} fill={color} radius={[4, 4, 0, 0]} maxBarSize={36} />
          </BarChart>
        </ResponsiveContainer>
      }
      table={<SimpleTable head={[t('Week of'), name]} rows={data.map((d) => [dateShort(String(d.week_start)), d[dataKey] === null ? '—' : format(Number(d[dataKey]))])} />}
    />
  )
}

// -------------------------------------------------------------
// Class heatmap: sequential one-hue ramp (light = low, dark = high)
// -------------------------------------------------------------
const RAMP = ['#cce3fd', '#b6d5f8', '#9dc8f7', '#84b9f3', '#6aabf1', '#519ced', '#338ced', '#257de0', '#2370cd', '#1b64be', '#1757ac', '#0f4a96', '#0e3d7e']
const rampColor = (v: number) => RAMP[Math.min(RAMP.length - 1, Math.floor(Math.max(0, Math.min(1, v)) * RAMP.length))]
const rampInk = (v: number) => (v >= 0.5 ? '#ffffff' : '#191919')

export function Heatmap({ students, concepts, cells }: {
  students: { id: string; name: string }[]
  concepts: { id: string; name: string }[]
  cells: { student_id: string; concept_id: string; score: number }[]
}) {
  const { t } = useT()
  const [hover, setHover] = useState<{ s: string; c: string; v: number } | null>(null)
  const lookup = new Map(cells.map((c) => [`${c.student_id}|${c.concept_id}`, c.score]))
  const table = (
    <SimpleTable
      head={[t('Student'), ...concepts.map((c) => c.name)]}
      rows={students.map((s) => [s.name, ...concepts.map((c) => { const v = lookup.get(`${s.id}|${c.id}`); return v === undefined ? '—' : pct(v) })])}
    />
  )
  const grid = (
    <div className="overflow-x-auto">
      <table className="border-separate" style={{ borderSpacing: 2 }}>
        <thead>
          <tr>
            <th />
            {concepts.map((c) => (
              <th key={c.id} className="h-28 w-12 align-bottom">
                <div className="mx-auto w-4 origin-bottom-left translate-x-5 -rotate-45 whitespace-nowrap text-left text-[11px] font-normal text-muted" title={c.name}>
                  {c.name.length > 22 ? `${c.name.slice(0, 20)}…` : c.name}
                </div>
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {students.map((s) => (
            <tr key={s.id}>
              <th className="whitespace-nowrap pr-3 text-right text-xs font-normal text-muted">{s.name}</th>
              {concepts.map((c) => {
                const v = lookup.get(`${s.id}|${c.id}`)
                return (
                  <td key={c.id} className="p-0">
                    {v === undefined ? (
                      <div className="size-12 rounded-md bg-surface-2" aria-label={`${s.name}, ${c.name}: ${t('not assessed')}`} />
                    ) : (
                      <button
                        className="tabular grid size-12 place-items-center rounded-md text-[11px] font-medium transition hover:ring-2 hover:ring-[var(--text-primary)] focus:ring-2"
                        style={{ background: rampColor(v), color: rampInk(v) }}
                        onMouseEnter={() => setHover({ s: s.name, c: c.name, v })}
                        onFocus={() => setHover({ s: s.name, c: c.name, v })}
                        onMouseLeave={() => setHover(null)}
                        aria-label={`${s.name}, ${c.name}: ${pct(v)}`}
                      >
                        {Math.round(v * 100)}
                      </button>
                    )}
                  </td>
                )
              })}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
  return (
    <div>
      <div className="mb-3 flex flex-wrap items-center justify-between gap-3 text-xs text-muted">
        <div className="flex items-center gap-2">
          <span>0%</span>
          <span className="h-2 w-28 rounded-full sm:w-40" style={{ background: `linear-gradient(90deg, ${RAMP[0]}, ${RAMP[6]}, ${RAMP[12]})` }} />
          <span>{t('100% mastery')}</span>
        </div>
        <p className="h-4 tabular" aria-live="polite">{hover ? <><strong className="text-ink">{pct(hover.v)}</strong> · {hover.s} · {hover.c}</> : t('Hover a cell for details')}</p>
      </div>
      <ChartFrame chart={grid} table={table} height={Math.max(200, students.length * 52 + 120)} />
    </div>
  )
}

// -------------------------------------------------------------
// Topic scores against the class average (one or two series)
// -------------------------------------------------------------
export function TopicCompare({ items }: { items: { name: string; score: number; classAverage?: number | null }[] }) {
  const { t } = useT()
  const withClass = items.some((d) => d.classAverage != null)
  const col = useLabelColumn()
  const data = [...items].sort((a, b) => a.score - b.score).map((d) => ({
    short: clip(d.name, col.max), full: d.name, Score: d.score, Class: d.classAverage ?? null,
  }))
  const height = Math.max(160, data.length * (withClass ? 52 : 36) + 40)
  return (
    <div>
      {withClass && (
        <div className="mb-1 flex flex-wrap gap-x-4 gap-y-1 text-xs text-muted" aria-hidden>
          <span className="flex items-center gap-1.5"><span className="size-2.5 rounded-sm bg-[var(--series-1)]" /> {t('This student')}</span>
          <span className="flex items-center gap-1.5"><span className="size-2.5 rounded-sm bg-[var(--series-2)]" /> {t('Class average')}</span>
          <span className="flex items-center gap-1.5"><span className="h-3 border-l border-dashed border-[var(--axis)]" /> {t('Mastery line')}</span>
        </div>
      )}
      <ChartFrame
        height={height}
        chart={
          <ResponsiveContainer>
            <BarChart data={data} layout="vertical" margin={{ top: 4, right: 16, bottom: 0, left: 8 }} barGap={2} barCategoryGap={10}>
              <CartesianGrid stroke="var(--grid)" horizontal={false} />
              <XAxis type="number" domain={[0, 1]} tick={AXIS_TICK} axisLine={{ stroke: 'var(--axis)' }} tickLine={false} tickFormatter={(v) => pct(v)} />
              <YAxis type="category" dataKey="short" width={col.width} tick={AXIS_TICK} axisLine={false} tickLine={false} />
              <ReferenceLine x={0.75} stroke="var(--axis)" strokeDasharray="4 4" />
              <Tooltip cursor={{ fill: 'var(--grid)', opacity: 0.4 }} content={(p) => <ChartTooltip {...p} valueFormatter={(v) => pct(v)} labelFormatter={(l, row) => (row as { full?: string } | undefined)?.full ?? String(l)} />} />
              <Bar animationDuration={600} dataKey="Score" name={t('This student')} fill="var(--series-1)" radius={[0, 4, 4, 0]} maxBarSize={withClass ? 14 : 20} />
              {withClass && <Bar animationDuration={600} dataKey="Class" name={t('Class average')} fill="var(--series-2)" radius={[0, 4, 4, 0]} maxBarSize={14} />}
            </BarChart>
          </ResponsiveContainer>
        }
        table={<SimpleTable head={withClass ? [t('Topic'), t('This student'), t('Class average')] : [t('Topic'), t('Score')]}
          rows={data.map((d) => withClass ? [d.full, pct(d.Score), d.Class == null ? '—' : pct(d.Class)] : [d.full, pct(d.Score)])} />}
      />
    </div>
  )
}

// -------------------------------------------------------------
// Question by question: time taken against the expected time, coloured by result
// -------------------------------------------------------------
export type TimelineItem = { n: number; topic: string; seconds: number | null; expected: number | null; result: 'right' | 'wrong' | 'unsure'; hint?: boolean }

const RESULT_FILL = { right: 'var(--status-good)', wrong: 'var(--status-critical)', unsure: 'var(--status-warning)' } as const

export function QuestionTimeline({ items }: { items: TimelineItem[] }) {
  const { t } = useT()
  const useRatio = items.every((d) => d.expected && d.expected > 0 && d.seconds != null)
  const label = { right: t('Right'), wrong: t('Wrong'), unsure: t('Not sure') }
  const data = items.map((d) => ({
    ...d, q: `Q${d.n}`,
    value: d.seconds == null ? 0 : useRatio ? Math.min(3, d.seconds / (d.expected as number)) : d.seconds,
  }))
  return (
    <div>
      <div className="mb-1 flex flex-wrap gap-4 text-xs text-muted" aria-hidden>
        {(['right', 'wrong', 'unsure'] as const).filter((k) => items.some((d) => d.result === k)).map((k) => (
          <span key={k} className="flex items-center gap-1.5"><span className="size-2.5 rounded-sm" style={{ background: RESULT_FILL[k] }} /> {label[k]}</span>
        ))}
        {useRatio && <span className="flex items-center gap-1.5"><span className="w-3 border-t border-dashed border-[var(--axis)]" /> {t('Expected time')}</span>}
      </div>
      <ChartFrame
        height={260}
        chart={
          <ResponsiveContainer>
            <BarChart data={data} margin={{ top: 8, right: 8, bottom: 0, left: 0 }} barCategoryGap={2}>
              <CartesianGrid stroke="var(--grid)" vertical={false} />
              <XAxis dataKey="q" tick={AXIS_TICK} axisLine={{ stroke: 'var(--axis)' }} tickLine={false} interval="preserveStartEnd" />
              <YAxis tick={AXIS_TICK} axisLine={false} tickLine={false} width={44} domain={useRatio ? [0, 3] : [0, 'auto']}
                tickFormatter={(v) => useRatio ? `${v}×` : `${v}s`} />
              {useRatio && <ReferenceLine y={1} stroke="var(--axis)" strokeDasharray="4 4" />}
              <Tooltip cursor={{ fill: 'var(--grid)', opacity: 0.4 }} content={({ active, payload }) => {
                const d = active && payload?.[0]?.payload as (typeof data)[number] | undefined
                if (!d) return null
                return (
                  <div className="rounded-xl border border-line-strong bg-surface px-3 py-2 text-xs shadow-lg">
                    <p className="font-medium">{d.q} · {label[d.result]}{d.hint ? ` · ${t('Used a hint')}` : ''}</p>
                    <p className="text-muted">{d.topic}</p>
                    <p className="tabular">{d.seconds == null ? '—' : t('{s}s', { s: d.seconds })}{d.expected ? ` · ${t('expected {s}s', { s: d.expected })}` : ''}</p>
                  </div>
                )
              }} />
              <Bar dataKey="value" radius={[4, 4, 0, 0]} maxBarSize={22} animationDuration={600}>
                {data.map((d) => <Cell key={d.n} fill={RESULT_FILL[d.result]} />)}
              </Bar>
            </BarChart>
          </ResponsiveContainer>
        }
        table={<SimpleTable head={[t('Question'), t('Topic'), t('Result'), t('Time'), t('Expected')]}
          rows={items.map((d) => [`Q${d.n}`, d.topic, label[d.result] + (d.hint ? ` (${t('Used a hint')})` : ''), d.seconds == null ? '—' : `${d.seconds}s`, d.expected ? `${d.expected}s` : '—'])} />}
      />
    </div>
  )
}
