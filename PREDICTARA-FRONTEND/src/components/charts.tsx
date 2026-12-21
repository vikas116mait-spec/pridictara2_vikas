import clsx from 'clsx'
import { Table2, BarChart3 } from 'lucide-react'
import { useState, type ReactNode } from 'react'
import {
  Bar,
  BarChart,
  CartesianGrid,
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

const AXIS_TICK = { fill: 'var(--text-secondary)', fontSize: 12 }

// -------------------------------------------------------------
// Shared tooltip: value leads (strong), label follows; line keys, not boxes.
// -------------------------------------------------------------
interface TooltipProps {
  active?: boolean
  payload?: ReadonlyArray<{ dataKey?: unknown; value?: unknown; color?: string; name?: unknown }>
  label?: unknown
  valueFormatter?: (v: number) => string
  labelFormatter?: (l: unknown) => ReactNode
}

function ChartTooltip({ active, payload, label, labelFormatter, valueFormatter }: TooltipProps) {
  if (!active || !payload?.length) return null
  return (
    <div className="rounded-xl border border-black/10 bg-[var(--surface-1)] px-3 py-2 text-xs shadow-lg dark:border-white/15">
      <p className="mb-1 text-[var(--text-secondary)]">{labelFormatter ? labelFormatter(label) : String(label)}</p>
      {payload.map((p) => (
        <p key={String(p.dataKey)} className="flex items-center gap-2">
          <span className="inline-block h-0.5 w-3 rounded" style={{ background: p.color }} />
          <strong className="tabular text-sm text-[var(--text-primary)]">{valueFormatter ? valueFormatter(Number(p.value)) : String(p.value)}</strong>
          <span className="text-[var(--text-secondary)]">{String(p.name ?? '')}</span>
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
      <div className="mb-2 flex justify-end">
        <div className="inline-flex rounded-lg border border-black/10 p-0.5 text-xs dark:border-white/15" role="tablist">
          {(['chart', 'table'] as const).map((v) => (
            <button
              key={v}
              role="tab"
              aria-selected={view === v}
              onClick={() => setView(v)}
              className={clsx('flex items-center gap-1 rounded-md px-2 py-1', view === v ? 'bg-black/[0.06] font-medium dark:bg-white/10' : 'text-[var(--text-secondary)]')}
            >
              {v === 'chart' ? <BarChart3 className="size-3" /> : <Table2 className="size-3" />} {v === 'chart' ? t('Chart') : t('Table')}
            </button>
          ))}
        </div>
      </div>
      {view === 'chart' ? <div style={{ height }}>{chart}</div> : <div className="max-h-[320px] overflow-auto">{table}</div>}
    </div>
  )
}

function SimpleTable({ head, rows }: { head: string[]; rows: (string | number)[][] }) {
  return (
    <table className="w-full text-sm">
      <thead>
        <tr className="border-b border-black/10 text-left text-xs text-[var(--text-secondary)] dark:border-white/10">
          {head.map((h) => <th key={h} className="py-2 pr-4 font-medium">{h}</th>)}
        </tr>
      </thead>
      <tbody className="tabular">
        {rows.map((r, i) => (
          <tr key={i} className="border-b border-black/5 dark:border-white/5">
            {r.map((c, j) => <td key={j} className="py-1.5 pr-4">{c}</td>)}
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
  const v = Math.max(0, Math.min(1, value))
  return (
    <div className="relative grid place-items-center" style={{ width: size, height: size }} role="img" aria-label={`${label ?? t('Score')}: ${pct(v)}`}>
      <svg width={size} height={size} className="-rotate-90">
        <circle cx={size / 2} cy={size / 2} r={r} fill="none" stroke="var(--grid)" strokeWidth={10} />
        <circle
          cx={size / 2} cy={size / 2} r={r} fill="none" stroke="url(#ring)" strokeWidth={10} strokeLinecap="round"
          strokeDasharray={c} strokeDashoffset={c * (1 - v)} style={{ transition: 'stroke-dashoffset 1s ease-out' }}
        />
        <defs>
          <linearGradient id="ring" x1="0" y1="0" x2="1" y2="1">
            <stop offset="0" stopColor="var(--series-1)" />
            <stop offset="1" stopColor="var(--series-7)" />
          </linearGradient>
        </defs>
      </svg>
      <div className="absolute text-center">
        <p className="text-3xl font-bold tracking-tight">{pct(v)}</p>
        {label && <p className="text-xs text-[var(--text-secondary)]">{label}</p>}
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
  const data = [...items].sort((a, b) => a.score - b.score).map((d) => ({ ...d, short: d.name.length > 28 ? `${d.name.slice(0, 26)}…` : d.name }))
  const height = Math.max(160, data.length * 38 + 40)
  return (
    <ChartFrame
      height={height}
      chart={
        <ResponsiveContainer>
          <BarChart data={data} layout="vertical" margin={{ top: 4, right: 24, bottom: 0, left: 8 }} barCategoryGap={8}>
            <CartesianGrid stroke="var(--grid)" horizontal={false} />
            <XAxis type="number" domain={[0, 1]} tick={AXIS_TICK} axisLine={{ stroke: 'var(--axis)' }} tickLine={false} tickFormatter={(v) => pct(v)} />
            <YAxis type="category" dataKey="short" width={170} tick={AXIS_TICK} axisLine={false} tickLine={false} />
            <ReferenceLine x={0.75} stroke="var(--axis)" strokeDasharray="4 4" />
            <Tooltip cursor={{ fill: 'var(--grid)', opacity: 0.4 }} content={(p) => <ChartTooltip {...p} valueFormatter={(v) => pct(v)} labelFormatter={(l) => data.find((d) => d.short === l)?.name ?? String(l)} />} />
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
  const data = items.map((d) => ({ name: d.concept_name.length > 26 ? `${d.concept_name.slice(0, 24)}…` : d.concept_name, full: d.concept_name, Before: d.mastery_before, After: d.mastery_after }))
  const height = Math.max(160, data.length * 56 + 40)
  return (
    <div>
      <div className="mb-1 flex gap-4 text-xs text-[var(--text-secondary)]" aria-hidden>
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
              <YAxis type="category" dataKey="name" width={160} tick={AXIS_TICK} axisLine={false} tickLine={false} />
              <Tooltip cursor={{ fill: 'var(--grid)', opacity: 0.4 }} content={(p) => <ChartTooltip {...p} valueFormatter={(v) => pct(v)} labelFormatter={(l) => data.find((d) => d.name === l)?.full ?? String(l)} />} />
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
                <div className="mx-auto w-4 origin-bottom-left translate-x-5 -rotate-45 whitespace-nowrap text-left text-[11px] font-normal text-[var(--text-secondary)]" title={c.name}>
                  {c.name.length > 22 ? `${c.name.slice(0, 20)}…` : c.name}
                </div>
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {students.map((s) => (
            <tr key={s.id}>
              <th className="whitespace-nowrap pr-3 text-right text-xs font-normal text-[var(--text-secondary)]">{s.name}</th>
              {concepts.map((c) => {
                const v = lookup.get(`${s.id}|${c.id}`)
                return (
                  <td key={c.id} className="p-0">
                    {v === undefined ? (
                      <div className="size-12 rounded-md bg-black/[0.03] dark:bg-white/[0.04]" aria-label={`${s.name}, ${c.name}: ${t('not assessed')}`} />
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
      <div className="mb-3 flex flex-wrap items-center justify-between gap-3 text-xs text-[var(--text-secondary)]">
        <div className="flex items-center gap-2">
          <span>0%</span>
          <span className="h-2 w-40 rounded-full" style={{ background: `linear-gradient(90deg, ${RAMP[0]}, ${RAMP[6]}, ${RAMP[12]})` }} />
          <span>{t('100% mastery')}</span>
        </div>
        <p className="h-4 tabular" aria-live="polite">{hover ? <><strong className="text-[var(--text-primary)]">{pct(hover.v)}</strong> · {hover.s} · {hover.c}</> : t('Hover a cell for details')}</p>
      </div>
      <ChartFrame chart={grid} table={table} height={Math.max(200, students.length * 52 + 120)} />
    </div>
  )
}
