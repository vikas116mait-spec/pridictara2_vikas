import clsx from 'clsx'
import { ArrowRight, BadgeCheck, CircleAlert, ExternalLink, GitBranch, Lightbulb, List, Network, Pencil, PlayCircle, Plus, Trash2, X } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import { Button, Card, CardHeader, ErrorState, Input, PageHeader, Pill, ProgressBar, Select, Spinner, StatusBadge } from '../../components/ui'
import { ApiError, post, qs } from '../../lib/api'
import { useApi } from '../../lib/hooks'
import type { Chapter } from '../../lib/types'
import ConceptGraph from './ConceptGraph'
import { AddLink, ChapterContent, ChapterTools, ConceptDialog, DeleteConceptDialog, QuestionBank, removeLink } from './CurriculumEditor'

interface CigRecord { id: string; name: string; description: string; source_or_target: string; relation: string; status: string; evidence_or_trigger: string; intervention_or_followup: string; verified_by?: string | null }
interface ChapterGraph { chapter_id: string; concepts: CigRecord[]; edges: CigRecord[]; misconceptions: CigRecord[]; interventions: CigRecord[]; resources?: CigRecord[] }
interface Stats { total_records: number; verified: number; completion_pct: number; chapters: { chapter_id: string; completion_pct: number; total: number }[] }

const STATUS = { verified: { status: 'good', label: 'Verified' }, needs_revision: { status: 'serious', label: 'Needs revision' }, draft: { status: 'neutral', label: 'Draft' } } as const

export default function Curriculum() {
  const [grade, setGrade] = useState(6)
  const [subject, setSubject] = useState('Mathematics')
  const chapters = useApi<{ chapters: Chapter[] }>(`/knowledge-graph/chapters${qs({ class_level: grade, subject })}`)
  const stats = useApi<Stats>(`/knowledge-graph/verification-stats${qs({ class_level: grade, subject })}`)
  const [chapterId, setChapterId] = useState<string | null>(null)
  const wanted = useRef<string | null>(null)
  useEffect(() => {
    // Keep the chapter the teacher is working on when the list reloads after an edit.
    const list = chapters.data?.chapters ?? []
    setChapterId((current) => {
      const keep = wanted.current ?? current
      wanted.current = null
      return list.some((c) => c.id === keep) ? keep : list[0]?.id ?? null
    })
  }, [chapters.data])
  const graph = useApi<ChapterGraph>(chapterId ? `/knowledge-graph/chapter/${chapterId}` : null)
  const [selected, setSelected] = useState<string | null>(null)
  const [verifyError, setVerifyError] = useState<string | null>(null)
  const [conceptDialog, setConceptDialog] = useState<'new' | 'edit' | 'delete' | null>(null)
  const [version, setVersion] = useState(0)
  const [view, setView] = useState<'graph' | 'list'>('graph')

  function refresh() {
    graph.reload()
    stats.reload()
    chapters.reload()
    setVersion((v) => v + 1)
  }

  if (chapters.error) return <ErrorState error={chapters.error} onRetry={chapters.reload} />
  const g = graph.data
  const nameOf = (id: string) => g?.concepts.find((c) => c.id === id)?.name ?? id
  const focus = selected ?? g?.concepts[0]?.id ?? null
  const focusConcept = g?.concepts.find((c) => c.id === focus)
  const links = (g?.edges ?? []).map((e) => ({ e, parts: e.source_or_target.split('->').map((s) => s.trim()) }))
  const incoming = links.filter((l) => l.parts[1] === focus)
  const outgoing = links.filter((l) => l.parts[0] === focus)
  const resources = (g?.resources ?? []).filter((x) => x.source_or_target === focus)
  const misconceptions = (g?.misconceptions ?? []).filter((m) => m.source_or_target.split(/[/,;\s]+/).includes(focus ?? ''))

  async function verify(id: string, status: 'verified' | 'needs_revision') {
    setVerifyError(null)
    try {
      await post(`/knowledge-graph/verify/${id}`, { status })
    } catch (e) {
      setVerifyError(e instanceof Error ? e.message : 'Could not save the review')
    }
    refresh()
  }

  async function unlink(edgeId: string) {
    setVerifyError(null)
    try {
      await removeLink(edgeId)
    } catch (e) {
      setVerifyError(e instanceof Error ? e.message : 'Could not remove the link')
    }
    refresh()
  }

  const chapter = chapters.data?.chapters.find((c) => c.id === chapterId) ?? null
  const nextNumber = Math.min(99, Math.max(0, ...(chapters.data?.chapters ?? []).map((c) => c.number)) + 1)

  return (
    <div>
      <PageHeader
        eyebrow="Curriculum" title="Concept intelligence graph" subtitle="Chapters, concepts, how they depend on each other, and the questions that test them."
        action={<ChapterTools grade={grade} subject={subject} chapter={chapter} nextNumber={nextNumber} onChanged={(id) => { wanted.current = id ?? null; setSelected(null); refresh() }} />}
      />
      {verifyError && <p role="alert" className="mb-4 rounded-xl bg-red-50 px-4 py-2 text-sm text-red-700 dark:bg-red-500/10 dark:text-red-300">{verifyError}</p>}
      <div className="mb-6 flex flex-wrap items-end gap-3">
        <div className="w-36"><Select label="Grade" value={grade} onChange={(e) => setGrade(Number(e.target.value))}>{[5, 6, 7, 8, 9, 10].map((g) => <option key={g} value={g}>Grade {g}</option>)}</Select></div>
        <div className="w-44"><Select label="Subject" value={subject} onChange={(e) => setSubject(e.target.value)}><option>Mathematics</option><option>Science</option></Select></div>
        {stats.data && (
          <div className="min-w-56 flex-1">
            <p className="mb-1 text-sm"><span className="font-medium">{stats.data.completion_pct}%</span> <span className="text-[var(--text-secondary)]">of {stats.data.total_records} records verified</span></p>
            <ProgressBar value={stats.data.completion_pct / 100} label="Verification progress" />
          </div>
        )}
      </div>

      <div className="grid gap-6 lg:grid-cols-[260px_1fr]">
        <Card className="h-fit p-2">
          {chapters.loading && !chapters.data ? <Spinner /> : chapters.data?.chapters.map((c) => {
            const pctDone = stats.data?.chapters.find((s) => s.chapter_id === c.id)?.completion_pct ?? 0
            return (
              <button key={c.id} onClick={() => { setChapterId(c.id); setSelected(null) }} className={clsx('w-full rounded-xl px-3 py-2.5 text-left', chapterId === c.id ? 'bg-brand-50 dark:bg-brand-900/25' : 'hover:bg-black/[0.03] dark:hover:bg-white/[0.04]')}>
                <p className="text-sm font-medium">{c.number}. {c.name}</p>
                <p className="text-xs text-[var(--text-secondary)]">{c.concept_count} concepts · {c.question_count ?? 0} questions · {pctDone}% verified</p>
              </button>
            )
          })}
        </Card>

        {graph.loading && !g ? <Spinner /> : g && chapterId && (
          <div>
          <ChapterContent key={chapterId} chapterId={chapterId} version={version} onChanged={refresh} />
          <div className="mb-3 inline-flex rounded-xl border border-black/10 p-1 dark:border-white/15" role="tablist" aria-label="Concept view">
            {([['graph', 'Graph', Network], ['list', 'List', List]] as const).map(([key, label, Icon]) => (
              <button key={key} role="tab" aria-selected={view === key} onClick={() => setView(key)} className={clsx('flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-sm', view === key ? 'bg-brand-600 text-white' : 'text-[var(--text-secondary)]')}>
                <Icon className="size-4" /> {label}
              </button>
            ))}
          </div>
          {view === 'graph' && (
            <Card className="mb-6">
              <CardHeader icon={Network} title="Concept graph" subtitle={`${g.concepts.length} concepts · ${g.edges.length} links · select a concept to see its details below`} action={<Button size="sm" variant="secondary" icon={Plus} onClick={() => setConceptDialog('new')}>Add concept</Button>} />
              <ConceptGraph
                nodes={g.concepts.map((c) => ({ id: c.id, name: c.name, status: c.status }))}
                edges={links.filter((l) => l.parts.length === 2).map((l) => ({ id: l.e.id, source: l.parts[0], target: l.parts[1], relation: l.e.relation }))}
                selected={focus} onSelect={setSelected}
              />
            </Card>
          )}
          <div className="grid gap-6 xl:grid-cols-2">
            <Card className={clsx(view === 'graph' && 'hidden')}>
              <CardHeader icon={Network} title="Concepts" subtitle={`${g.concepts.length} concepts · ${g.edges.length} links`} action={<Button size="sm" variant="secondary" icon={Plus} onClick={() => setConceptDialog('new')}>Add concept</Button>} />
              <ul className="max-h-[560px] space-y-1 overflow-auto p-3">
                {g.concepts.map((c) => (
                  <li key={c.id}>
                    <button onClick={() => setSelected(c.id)} className={clsx('flex w-full items-center justify-between gap-2 rounded-xl px-3 py-2 text-left text-sm', focus === c.id ? 'bg-brand-600 text-white' : 'hover:bg-black/[0.03] dark:hover:bg-white/[0.04]')}>
                      <span><span className={clsx('mr-2 font-mono text-xs', focus === c.id ? 'text-white/70' : 'text-[var(--text-secondary)]')}>{c.id}</span>{c.name}</span>
                      {c.status === 'verified' && <BadgeCheck className={clsx('size-4 shrink-0', focus === c.id ? 'text-white' : 'text-[var(--status-good)]')} aria-label="Verified" />}
                    </button>
                  </li>
                ))}
              </ul>
            </Card>

            {focusConcept && (
              <Card className="h-fit animate-fade-up">
                <div className="p-5">
                  <div className="flex items-start justify-between gap-3">
                    <div><p className="font-mono text-xs text-[var(--text-secondary)]">{focusConcept.id}</p><p className="text-lg font-semibold">{focusConcept.name}</p></div>
                    <StatusBadge {...(STATUS[focusConcept.status as keyof typeof STATUS] ?? STATUS.draft)} />
                  </div>
                  {focusConcept.description && <p className="mt-2 text-sm text-[var(--text-secondary)]">{focusConcept.description}</p>}
                  <div className="mt-3 flex gap-2">
                    <button onClick={() => verify(focusConcept.id, 'verified')} className="text-xs font-medium text-brand-600 hover:underline dark:text-brand-300">Mark verified</button>
                    <button onClick={() => verify(focusConcept.id, 'needs_revision')} className="text-xs font-medium text-[var(--text-secondary)] hover:underline">Flag for revision</button>
                    <span className="flex-1" />
                    <button onClick={() => setConceptDialog('edit')} className="inline-flex items-center gap-1 text-xs font-medium text-[var(--text-secondary)] hover:underline"><Pencil className="size-3" /> Edit</button>
                    <button onClick={() => setConceptDialog('delete')} className="inline-flex items-center gap-1 text-xs font-medium text-[var(--text-secondary)] hover:underline"><Trash2 className="size-3" /> Delete</button>
                  </div>
                </div>
                <div className="space-y-5 border-t border-black/5 p-5 dark:border-white/10">
                  <Section icon={GitBranch} title="Builds on" empty="No prerequisites in this chapter">
                    {incoming.map(({ e, parts }) => <LinkRow key={e.id} label={nameOf(parts[0])} id={parts[0]} relation={e.relation} onClick={() => setSelected(parts[0])} onRemove={() => unlink(e.id)} />)}
                  </Section>
                  <AddLink target={focusConcept.id} candidates={g.concepts.filter((c) => c.id !== focus && !incoming.some((l) => l.parts[0] === c.id) && !outgoing.some((l) => l.parts[1] === c.id))} onChanged={refresh} />
                  <Section icon={ArrowRight} title="Unlocks" empty="Nothing depends on this yet">
                    {outgoing.map(({ e, parts }) => <LinkRow key={e.id} label={nameOf(parts[1])} id={parts[1]} relation={e.relation} onClick={() => setSelected(parts[1])} onRemove={() => unlink(e.id)} />)}
                  </Section>
                  <Section icon={PlayCircle} title="Videos and activities" empty="None attached. Add a link and it appears in this concept's learning module.">
                    {resources.map((res) => (
                      <div key={res.id} className="flex items-center gap-1">
                        <a href={res.evidence_or_trigger} target="_blank" rel="noopener noreferrer" className="flex min-w-0 flex-1 items-center justify-between gap-2 rounded-xl border border-black/[0.06] px-3 py-2 text-sm hover:border-brand-400 dark:border-white/10">
                          <span className="truncate">{res.name}</span>
                          <span className="flex shrink-0 items-center gap-2"><Pill>{res.relation === 'activity' ? 'activity' : 'video'}</Pill><ExternalLink className="size-3.5 text-[var(--text-secondary)]" /></span>
                        </a>
                        <button onClick={() => unlink(res.id)} aria-label={`Remove ${res.name}`} title="Remove" className="rounded-lg p-1.5 text-[var(--text-secondary)] hover:bg-black/[0.05] dark:hover:bg-white/[0.08]"><X className="size-4" /></button>
                      </div>
                    ))}
                  </Section>
                  <AddResource key={focusConcept.id} conceptId={focusConcept.id} onChanged={refresh} />
                  <Section icon={CircleAlert} title="Common misconceptions" empty="None recorded">
                    {misconceptions.map((m) => (
                      <div key={m.id} className="rounded-xl bg-black/[0.03] p-3 text-sm dark:bg-white/[0.04]">
                        <p className="font-medium">{m.name}</p>
                        {m.evidence_or_trigger && <p className="mt-1 text-xs text-[var(--text-secondary)]"><Lightbulb className="mr-1 inline size-3" />{m.evidence_or_trigger}</p>}
                      </div>
                    ))}
                  </Section>
                </div>
              </Card>
            )}
            {focusConcept && <QuestionBank key={focusConcept.id} concept={focusConcept} chapterId={chapterId} aiVersion={version} onChanged={refresh} />}
          </div>
          {conceptDialog === 'new' && <ConceptDialog chapterId={chapterId} concept={null} others={g.concepts} onClose={() => setConceptDialog(null)} onSaved={(id) => { setConceptDialog(null); if (id) setSelected(id); refresh() }} />}
          {conceptDialog === 'edit' && focusConcept && <ConceptDialog chapterId={chapterId} concept={focusConcept} others={[]} onClose={() => setConceptDialog(null)} onSaved={() => { setConceptDialog(null); refresh() }} />}
          {conceptDialog === 'delete' && focusConcept && <DeleteConceptDialog concept={focusConcept} onClose={() => setConceptDialog(null)} onSaved={() => { setConceptDialog(null); setSelected(null); refresh() }} />}
          </div>
        )}
      </div>
    </div>
  )
}

function Section({ icon: Icon, title, empty, children }: { icon: typeof Network; title: string; empty: string; children: React.ReactNode[] }) {
  return (
    <div>
      <p className="mb-2 flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wider text-[var(--text-secondary)]"><Icon className="size-3.5" /> {title}</p>
      {children.length ? <div className="space-y-1.5">{children}</div> : <p className="text-sm text-[var(--text-secondary)]">{empty}</p>}
    </div>
  )
}

function LinkRow({ label, id, relation, onClick, onRemove }: { label: string; id: string; relation: string; onClick: () => void; onRemove: () => void }) {
  return (
    <div className="flex items-center gap-1">
      <button onClick={onClick} className="flex min-w-0 flex-1 items-center justify-between gap-2 rounded-xl border border-black/[0.06] px-3 py-2 text-left text-sm hover:border-brand-400 dark:border-white/10">
        <span><span className="mr-2 font-mono text-xs text-[var(--text-secondary)]">{id}</span>{label}</span>
        <Pill>{relation.replace(/_/g, ' ')}</Pill>
      </button>
      <button onClick={onRemove} aria-label={`Remove link with ${label}`} title="Remove this link" className="rounded-lg p-1.5 text-[var(--text-secondary)] hover:bg-black/[0.05] dark:hover:bg-white/[0.08]"><X className="size-4" /></button>
    </div>
  )
}

/** Attaches a concept video or interactive activity (a web link) to a concept's learning module. */
function AddResource({ conceptId, onChanged }: { conceptId: string; onChanged: () => void }) {
  const [title, setTitle] = useState('')
  const [url, setUrl] = useState('')
  const [kind, setKind] = useState('video')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  async function add() {
    setBusy(true)
    setError(null)
    try {
      await post(`/knowledge-graph/concept/${encodeURIComponent(conceptId)}/resource`, { title: title.trim(), url: url.trim(), kind })
      setTitle('')
      setUrl('')
      onChanged()
    } catch (e) {
      setError(e instanceof ApiError ? e.message : 'Could not add the link')
    } finally {
      setBusy(false)
    }
  }
  return (
    <div className="-mt-2">
      <div className="grid gap-2 sm:grid-cols-[1fr_1fr_auto_auto] sm:items-end">
        <Input aria-label="Title" placeholder="Title" value={title} onChange={(e) => setTitle(e.target.value)} maxLength={200} />
        <Input aria-label="Link" placeholder="https://…" value={url} onChange={(e) => setUrl(e.target.value)} maxLength={500} />
        <Select aria-label="Type" value={kind} onChange={(e) => setKind(e.target.value)}><option value="video">Video</option><option value="activity">Activity</option></Select>
        <Button size="sm" variant="secondary" disabled={!title.trim() || !url.trim()} loading={busy} onClick={add}>Add</Button>
      </div>
      {error && <p role="alert" className="mt-1 text-xs text-red-600 dark:text-red-300">{error}</p>}
    </div>
  )
}
