import { useMemo } from 'react'

export interface Reading {
  evidence?: string; student_id: string; concept_id: string; status: string; date: string; score: number
}

function progress(r?: Reading) {
  const value = r && Math.round(100 * r.score) + '%'
  if (r?.evidence === 'limited') return { color: '#475569', text: 'Recheck ' + value }
  if (r?.status === 'mastered') return { color: '#047857', text: 'On track ' + value }
  if (r?.status === 'developing') return { color: '#92400e', text: 'Developing ' + value }
  if (r?.status === 'weak') return { color: '#be123c', text: 'Practise ' + value }
  return { color: '#475569', text: r ? 'Limited evidence' : 'Not assessed' }
}

interface Node { id: string; name: string; status: string }
interface Edge { id: string; source: string; target: string; relation: string }

// Relations where the source has to be learned before the target (the same set the diagnosis uses).
const DEPENDENCY = new Set(['prerequisite_of', 'prerequisite_for', 'requires', 'supports'])

const NODE_W = 168
const NODE_H = 61
const COL_GAP = 64
const ROW_GAP = 14
const PAD = 16

const shorten = (s: string, n: number) => (s.length > n ? `${s.slice(0, n - 1)}…` : s)

/**
 * The chapter's concept graph, drawn left to right: a concept sits to the right of everything it builds on.
 * Solid arrows are "learn this first" links; dashed lines are other relationships.
 */
export default function ConceptGraph({ nodes, edges, selected, onSelect, readings }: { readings?: Map<string, Reading> | null; nodes: Node[]; edges: Edge[]; selected: string | null; onSelect: (id: string) => void }) {
  const layout = useMemo(() => {
    const ids = new Set(nodes.map((n) => n.id))
    const inside = edges.filter((e) => ids.has(e.source) && ids.has(e.target) && e.source !== e.target)
    // Column = length of the longest "learn first" chain leading to the concept. The pass count is capped so a
    // stray cycle in draft data cannot hang the page.
    const level = new Map(nodes.map((n) => [n.id, 0]))
    const deps = inside.filter((e) => DEPENDENCY.has(e.relation))
    for (let pass = 0; pass < nodes.length; pass++) {
      let moved = false
      for (const e of deps) {
        const want = (level.get(e.source) ?? 0) + 1
        if (want > (level.get(e.target) ?? 0) && want < nodes.length) {
          level.set(e.target, want)
          moved = true
        }
      }
      if (!moved) break
    }
    const columns: Node[][] = []
    for (const n of nodes) (columns[level.get(n.id) ?? 0] ??= []).push(n)
    const cols = Array.from(columns, (c) => c ?? [])
    const tallest = Math.max(1, ...cols.map((c) => c.length))
    const height = PAD * 2 + tallest * NODE_H + (tallest - 1) * ROW_GAP
    const pos = new Map<string, { x: number; y: number }>()
    cols.forEach((col, ci) => {
      const colHeight = col.length * NODE_H + (col.length - 1) * ROW_GAP
      const top = (height - colHeight) / 2
      col.forEach((n, ri) => pos.set(n.id, { x: PAD + ci * (NODE_W + COL_GAP), y: top + ri * (NODE_H + ROW_GAP) }))
    })
    const width = PAD * 2 + cols.length * NODE_W + (cols.length - 1) * COL_GAP
    const outside = edges.length - inside.length
    return { pos, inside, width, height, outside }
  }, [nodes, edges])

  if (!nodes.length) return <p className="p-5 text-sm text-muted">No concepts in this chapter yet.</p>
  const { pos, inside, width, height, outside } = layout
  const touches = (e: Edge) => selected != null && (e.source === selected || e.target === selected)

  return (
    <div>
      <div className="overflow-auto p-3" style={{ maxHeight: 620 }}>
        <svg width={width} height={height} viewBox={`0 0 ${width} ${height}`} role="group" aria-label="Concept graph">
          <defs>
            <marker id="cg-arrow" viewBox="0 0 8 8" refX="7" refY="4" markerWidth="7" markerHeight="7" orient="auto">
              <path d="M0,0 L8,4 L0,8 z" fill="var(--axis)" />
            </marker>
            <marker id="cg-arrow-on" viewBox="0 0 8 8" refX="7" refY="4" markerWidth="7" markerHeight="7" orient="auto">
              <path d="M0,0 L8,4 L0,8 z" fill="var(--series-1)" />
            </marker>
          </defs>
          {[...inside].sort((a, b) => Number(touches(a)) - Number(touches(b))).map((e) => {
            const a = pos.get(e.source)!
            const b = pos.get(e.target)!
            const forward = b.x > a.x
            const x1 = forward ? a.x + NODE_W : a.x + NODE_W / 2
            const y1 = forward ? a.y + NODE_H / 2 : a.y + (b.y > a.y ? NODE_H : 0)
            const x2 = forward ? b.x : b.x + NODE_W / 2
            const y2 = forward ? b.y + NODE_H / 2 : b.y + (b.y > a.y ? 0 : NODE_H)
            const bend = forward ? Math.max(24, (x2 - x1) / 2) : 0
            const d = forward ? `M${x1},${y1} C${x1 + bend},${y1} ${x2 - bend},${y2} ${x2},${y2}` : `M${x1},${y1} L${x2},${y2}`
            const on = touches(e)
            const dep = DEPENDENCY.has(e.relation)
            return (
              <path key={e.id} d={d} fill="none" stroke={on ? 'var(--series-1)' : 'var(--axis)'} strokeWidth={on ? 2 : 1.2}
                strokeDasharray={dep ? undefined : '4 4'} opacity={selected && !on ? 0.35 : 1} markerEnd={dep ? `url(#${on ? 'cg-arrow-on' : 'cg-arrow'})` : undefined}>
                <title>{`${e.source} → ${e.target}: ${e.relation.replace(/_/g, ' ')}`}</title>
              </path>
            )
          })}
          {nodes.map((n) => {
            const p = pos.get(n.id)!
            const on = n.id === selected
            const result = readings?.get(n.id)
            const state = readings ? progress(result) : null
            const caption = [n.name, state?.text, result && new Date(result.date).toLocaleDateString()].filter(Boolean).join(' · ')
            return (
              <g key={n.id} transform={`translate(${p.x},${p.y})`} onClick={() => onSelect(n.id)} onKeyDown={(ev) => { if (ev.key === 'Enter' || ev.key === ' ') { ev.preventDefault(); onSelect(n.id) } }}
                tabIndex={0} role="button" aria-pressed={on} aria-label={caption} className="cursor-pointer outline-none focus-visible:[&>rect]:stroke-[3]">
                <title>{caption}</title>
                <rect width={NODE_W} height={NODE_H} rx={10} fill={on ? 'var(--series-1)' : 'var(--surface-1)'} stroke={on ? 'var(--series-1)' : 'var(--axis)'} strokeWidth={1.2} />
                <text x={10} y={17} fontSize={10} fontFamily="ui-monospace, monospace" fill={on ? '#ffffff' : 'var(--text-secondary)'} opacity={on ? 0.85 : 1}>{n.id}</text>
                <text x={10} y={33} fontSize={12} fill={on ? '#ffffff' : 'var(--text-primary)'}>{shorten(n.name, 24)}</text>
                {state ? <g>
                  <rect x={7} y={38} width={NODE_W - 14} height={18} rx={5} fill={state.color} />
                  <text x={14} y={51} fill="white" fontSize={11} fontWeight={600}>{state.text}</text>
                </g> : <text x={10} y={50} fontSize={10} fill={on ? '#ffffff' : 'var(--text-secondary)'}>{n.status.replace(/_/g, ' ')}</text>}
                {!state && n.status === 'verified' && <circle cx={NODE_W - 12} cy={12} r={4} fill={on ? '#ffffff' : 'var(--status-good)'}><title>Verified</title></circle>}
              </g>
            )
          })}
        </svg>
      </div>
      <p className="flex flex-wrap gap-x-5 gap-y-1 border-t border-line px-5 py-3 text-xs text-muted">
        <span>Left to right: learn first → learn later</span>
        <span>Solid arrow: prerequisite link</span>
        <span>Dashed line: other relationship</span>
        {!readings && <span>Green dot: verified</span>}
        {outside > 0 && <span>{outside} link{outside === 1 ? '' : 's'} to other chapters or grades (see “Builds on” and “Unlocks”)</span>}
      </p>
    </div>
  )
}
