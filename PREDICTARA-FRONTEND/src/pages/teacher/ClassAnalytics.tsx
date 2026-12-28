import { useSubjectOptions } from '../../lib/useSubjectOptions'
import { Activity, BarChart3, CircleAlert, FileText, Grid3x3, HeartHandshake, Layers, Target, TrendingUp, Users } from 'lucide-react'
import { useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { Heatmap, MasteryBars, WeeklyBars } from '../../components/charts'
import { Alert, Avatar, Button, Card, CardHeader, EmptyState, ErrorState, FilterBar, Input, Modal, ModalActions, PageHeader, Pill, RiskBadge, Select, Spinner, StatTile, Textarea } from '../../components/ui'
import { ApiError, post, qs } from '../../lib/api'
import { CLASS_LEVELS } from '../../lib/classes'
import { ERROR_LABELS, humanize, pct, timeAgo } from '../../lib/format'
import { useApi } from '../../lib/hooks'
import { ClassPicker } from '../../components/ClassPicker'
import type { Chapter } from '../../lib/types'

interface Analytics {
  total_students_evaluated: number
  total_reports: number
  weekly_evaluations_count: number
  module_completion_rate_percent: number
  class_concept_gaps: { concept: string; student_count: number }[]
  recurring_misconceptions: { misconception: string; occurrences: number }[]
  candidate_misconceptions: { id: string; misconception: string; follow_up: string | null; student_count: number }[]
  students_requiring_intervention: { student_id: string; student_name: string; report_id: string; risk_level: string; weak_concepts: string[]; persistent_gaps: string[]; needs_further_intervention: boolean; recommended_modules: { module_id: string; concept_id: string; concept_name: string }[] }[]
  recent_interventions: { id: string; student_name: string; teacher_name: string; concept_id: string; observation: string; action_taken: string | null; recommended_module_name: string | null; mastery_before: number | null; mastery_after: number | null; mastery_after_source: string | null; measurement?: { score: number; date: string; questions: number; report_id: string } | null; improvement: number | null; created_at: string }[]
  module_effectiveness: { module_id: string; concept_id: string; concept_name: string; students_completed: number; students_measured: number; avg_mastery_before: number | null; avg_mastery_after: number | null; avg_change: number | null; students_improved: number }[]
  improvement: { students_with_two_or_more: number; students_improved: number; avg_first_accuracy: number | null; avg_latest_accuracy: number | null; retakes: number; concepts_remeasured: number; avg_mastery_change_on_retake: number | null; gaps_closed_on_retake: number; gaps_persisting_on_retake: number }
}
const signed = (v: number | null | undefined) => (v == null ? '—' : `${v > 0 ? '+' : ''}${Math.round(v * 100)} pts`)
interface HeatmapData { students: { id: string; name: string }[]; concepts: { id: string; name: string }[]; cells: { student_id: string; concept_id: string; score: number }[]; class_average: Record<string, number> }
interface Trends { weeks: { week_start: string; evaluations: number; avg_accuracy: number | null; practice_attempts: number; practice_accuracy: number | null; modules_completed: number }[] }

export default function ClassAnalytics() {
  const { subjects } = useSubjectOptions()
  const [subject, setSubject] = useState('all')
  const [grade, setGrade] = useState(0)
  const [chapterId, setChapterId] = useState('all')
  const [weeks, setWeeks] = useState(8)
  const [params] = useSearchParams()
  const [classId, setClassId] = useState(params.get('class_id') ?? '')
  // Chapter-wise reports need a grade and subject to list chapters from.
  const chapters = useApi<{ chapters: Chapter[] }>(grade && subject !== 'all' ? `/knowledge-graph/chapters${qs({ class_level: grade, subject })}` : null, true)
  const chapter = chapters.data?.chapters.some((c) => c.id === chapterId) ? chapterId : 'all'
  const filters = { subject, grade: grade || undefined, chapter_id: chapter === 'all' ? undefined : chapter, class_id: classId || undefined }
  const a = useApi<Analytics>(`/teacher/analytics${qs(filters)}`, true)
  const hm = useApi<HeatmapData>(`/analytics/class/heatmap${qs(filters)}`, true)
  const tr = useApi<Trends>(`/analytics/class/trends${qs({ weeks, ...filters })}`, true)
  const [logFor, setLogFor] = useState<{ student_id: string; student_name: string; report_id: string; concept: string } | null>(null)

  if (a.loading && !a.data) return <Spinner />
  if (a.error) return <ErrorState error={a.error} onRetry={a.reload} />
  if (hm.error) return <ErrorState error={hm.error} onRetry={hm.reload} />
  if (tr.error) return <ErrorState error={tr.error} onRetry={tr.reload} />
  const d = a.data!
  const conceptName = (id: string) => hm.data?.concepts.find((c) => c.id === id)?.name ?? humanize(id)
  const avgByConcept = hm.data ? hm.data.concepts.map((c) => ({ name: c.name, score: hm.data!.class_average[c.id] ?? 0 })) : []
  const refreshing = a.loading || hm.loading || tr.loading

  return (
    <div className={refreshing ? 'opacity-70 transition-opacity' : 'transition-opacity'}>
      <PageHeader eyebrow="Teacher" title="Class analytics" subtitle="Where your class stands, who needs help, and what is working."
        action={<Link to="/teacher/weekly"><Button variant="secondary" icon={FileText}>Weekly progress report</Button></Link>} />

      {/* Filters: one row above everything they scope */}
      <FilterBar>
        <ClassPicker value={classId} onChange={setClassId} />
        <div className="sm:w-44"><Select label="Subject" value={subject} onChange={(e) => { setChapterId('all'); setSubject(e.target.value) }}><option value="all">All subjects</option>{subjects.map(s => <option key={s}>{s}</option>)}</Select></div>
        <div className="sm:w-36"><Select label="Grade" value={grade} onChange={(e) => { setChapterId('all'); setGrade(Number(e.target.value)) }}><option value={0}>All grades</option>{CLASS_LEVELS.map((g) => <option key={g} value={g}>Grade {g}</option>)}</Select></div>
        <div className="col-span-2 sm:w-64"><Select label="Chapter" value={chapter} onChange={(e) => setChapterId(e.target.value)} disabled={!chapters.data}>
          <option value="all">{chapters.data ? 'All chapters' : 'Pick a subject and grade first'}</option>
          {chapters.data?.chapters.map((c) => <option key={c.id} value={c.id}>Ch {c.number}: {c.name}</option>)}
        </Select></div>
        <div className="col-span-2 sm:w-44"><Select label="Trend window" value={weeks} onChange={(e) => setWeeks(Number(e.target.value))}>{[4, 8, 12, 26].map((w) => <option key={w} value={w}>Last {w} weeks</option>)}</Select></div>
      </FilterBar>

      <div className="mb-6 grid grid-cols-2 gap-3 sm:gap-4 lg:grid-cols-4">
        <StatTile icon={Users} label="Students assessed" value={d.total_students_evaluated} />
        <StatTile icon={Activity} tone="violet" label="Diagnostics this week" value={d.weekly_evaluations_count} sub={`${d.total_reports} in total`} />
        <StatTile icon={HeartHandshake} tone="orange" label="Need intervention" value={d.students_requiring_intervention.length} />
        <StatTile icon={Layers} tone="aqua" label="Module completion" value={`${d.module_completion_rate_percent}%`} />
      </div>

      {d.total_reports === 0 ? (
        <Card><EmptyState icon={BarChart3} title="No data yet">{chapter !== 'all' || grade || subject !== 'all' || classId ? 'No diagnostics match these filters yet.' : 'Analytics fill in as students complete diagnostics.'}</EmptyState></Card>
      ) : (
        <div className="space-y-6">
          <Card>
            <CardHeader icon={TrendingUp} title="Improvement" subtitle="First and latest tests on the same grade, subject and selection. Gap closure requires a reassessment." />
            <div className="grid grid-cols-2 gap-3 p-5 pt-3 sm:gap-4 lg:grid-cols-4">
              <Figure label="Students with 2+ diagnostics" value={d.improvement.students_with_two_or_more} sub={`${d.improvement.students_improved} improved`} />
              <Figure label="Class accuracy, first → latest" value={d.improvement.avg_first_accuracy == null ? '—' : `${pct(d.improvement.avg_first_accuracy)} → ${pct(d.improvement.avg_latest_accuracy)}`} sub="Average over those students" />
              <Figure label="Mastery change on retake" value={signed(d.improvement.avg_mastery_change_on_retake)} sub={`${d.improvement.retakes} retake${d.improvement.retakes === 1 ? '' : 's'} · ${d.improvement.concepts_remeasured} concepts re-measured`} />
              <Figure label="Gaps closed / still open" value={`${d.improvement.gaps_closed_on_retake} / ${d.improvement.gaps_persisting_on_retake}`} sub="After practice and a retake" />
            </div>
          </Card>

          <Card>
            <CardHeader icon={Grid3x3} title="Mastery heatmap" subtitle="Latest score per student and concept. Darker means stronger; columns are sorted weakest first." />
            <div className="p-5 pt-3">{hm.data && hm.data.students.length ? <Heatmap {...hm.data} /> : <Spinner />}</div>
          </Card>

          <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
            <Card>
              <CardHeader icon={Activity} title="Diagnostics per week" />
              <div className="p-5 pt-3">{tr.loading ? <Spinner /> : tr.data && <WeeklyBars data={tr.data.weeks} dataKey="evaluations" name="Diagnostics" />}</div>
            </Card>
            <Card>
              <CardHeader icon={Target} title="Average accuracy per week" />
              <div className="p-5 pt-3">{tr.loading ? <Spinner /> : tr.data && <WeeklyBars data={tr.data.weeks} dataKey="avg_accuracy" name="Avg accuracy" color="var(--series-7)" format={(v) => pct(v)} domain={[0, 1]} />}</div>
            </Card>
          </div>

          <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
            <Card>
              <CardHeader icon={Target} title="Class average by concept" subtitle="The dashed line marks mastery (75%)" />
              <div className="p-5 pt-3">{avgByConcept.length ? <MasteryBars items={avgByConcept} /> : <Spinner />}</div>
            </Card>
            <Card>
              <CardHeader title="Recurring mistake patterns" subtitle="Across all diagnostics in scope" />
              <ul className="space-y-3 p-5 pt-4">
                {d.recurring_misconceptions.length === 0 && <p className="text-sm text-muted">None recorded.</p>}
                {d.recurring_misconceptions.map((m) => {
                  const max = d.recurring_misconceptions[0].occurrences
                  return (
                    <li key={m.misconception}>
                      <div className="flex justify-between text-sm"><span>{ERROR_LABELS[m.misconception] ?? humanize(m.misconception)}</span><span className="tabular font-medium">{m.occurrences}</span></div>
                      <div className="mt-1 h-2 rounded-full bg-surface-3"><div className="h-2 rounded-full bg-[var(--series-1)]" style={{ width: `${(m.occurrences / max) * 100}%` }} /></div>
                    </li>
                  )
                })}
              </ul>
            </Card>
          </div>

          <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
            <Card>
              <CardHeader icon={Layers} title="Module effectiveness" subtitle="Mastery of the module's concept before and after students completed it" />
              {d.module_effectiveness.length === 0 ? <p className="p-5 pt-3 text-sm text-muted">No modules completed yet.</p> : (
                <div className="overflow-x-auto p-3 pt-1">
                  <table className="w-full text-left text-sm">
                    <thead className="text-xs text-muted"><tr><th className="px-2 py-2 font-medium">Module</th><th className="px-2 py-2 font-medium">Completed</th><th className="px-2 py-2 font-medium">Before → after</th><th className="px-2 py-2 font-medium">Change</th></tr></thead>
                    <tbody className="divide-y divide-line">
                      {d.module_effectiveness.map((m) => (
                        <tr key={m.module_id}>
                          <td className="px-2 py-2">{m.concept_name}</td>
                          <td className="px-2 py-2 tabular">{m.students_completed}</td>
                          <td className="px-2 py-2 tabular">{m.students_measured ? `${pct(m.avg_mastery_before)} → ${pct(m.avg_mastery_after)}` : <span className="text-muted">Not re-assessed yet</span>}</td>
                          <td className="px-2 py-2 tabular font-medium">{m.students_measured ? `${signed(m.avg_change)} (${m.students_improved}/${m.students_measured} improved)` : '—'}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </Card>
            <Card>
              <CardHeader icon={CircleAlert} title="Possible misconceptions to check" subtitle="From the concept graph's library, raised only after repeated errors" />
              <ul className="space-y-3 p-5 pt-3">
                {d.candidate_misconceptions.length === 0 && <p className="text-sm text-muted">None raised.</p>}
                {d.candidate_misconceptions.map((m) => (
                  <li key={m.id} className="text-sm">
                    <p><span className="font-medium">{m.misconception}</span> <span className="text-muted">· {m.student_count} student{m.student_count === 1 ? '' : 's'}</span></p>
                    {m.follow_up && <p className="mt-0.5 text-xs text-muted">Follow-up: {m.follow_up}</p>}
                  </li>
                ))}
              </ul>
            </Card>
          </div>

          <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
            <Card>
              <CardHeader icon={HeartHandshake} title="Students needing support" subtitle="Open gaps and the latest diagnostic" />
              <ul className="divide-y divide-line p-2">
                {d.students_requiring_intervention.map((s) => (
                  <li key={s.student_id} className="flex flex-wrap items-center gap-x-3 gap-y-2 px-3 py-3">
                    <Avatar name={s.student_name} size="sm" />
                    <div className="min-w-0 flex-1 basis-40">
                      <Link to={`/students/${s.student_id}`} className="font-semibold hover:underline">{s.student_name}</Link>
                      <p className="truncate text-xs text-muted">{s.weak_concepts.map(conceptName).join(', ') || 'No weak concepts'}</p>
                      {s.recommended_modules.length > 0 && <p className="mt-0.5 truncate text-xs text-muted">Assign: {s.recommended_modules.map((m) => m.concept_name).join(' → ')}</p>}
                      {s.needs_further_intervention && <Pill tone="danger" className="mt-1">Gap still open after practice: {s.persistent_gaps.map(conceptName).join(', ')}</Pill>}
                    </div>
                    <div className="ml-11 flex items-center gap-2 sm:ml-0">
                      <RiskBadge level={s.risk_level} />
                      <Button size="sm" variant="secondary" onClick={() => setLogFor({ ...s, concept: s.persistent_gaps[0] ?? s.weak_concepts[0] ?? '' })}>Log action</Button>
                    </div>
                  </li>
                ))}
              </ul>
            </Card>
            <Card>
              <CardHeader title="Recent interventions" subtitle="First later skill check with enough evidence on the same topic. A change alone cannot tell us what caused it." />
              <ul className="divide-y divide-line p-2">
                {d.recent_interventions.length === 0 && <p className="px-3 py-4 text-sm text-muted">No interventions logged yet.</p>}
                {d.recent_interventions.map((iv) => (
                  <li key={iv.id} className="px-3 py-3 text-sm">
                    <p><span className="font-medium">{iv.student_name}</span> · {conceptName(iv.concept_id)}</p>
                    <p className="text-muted">{iv.observation}{iv.action_taken ? ` — ${iv.action_taken}` : ''}</p>
                    {iv.recommended_module_name && <p className="text-xs text-muted">Module assigned: {iv.recommended_module_name}</p>}
                    <p className="mt-1 text-xs text-muted">{iv.teacher_name} · {timeAgo(iv.created_at)}{iv.mastery_before != null && <> · mastery at the time {pct(iv.mastery_before)}</>}</p>
                    <div className="mt-1 space-y-1 text-xs">
                      <p>{iv.mastery_before == null ? 'No baseline' : 'Baseline ' + pct(iv.mastery_before)}
                        {iv.mastery_after_source === 'teacher' && ' · Teacher recorded ' + pct(iv.mastery_after)}</p>
                      {iv.measurement ? <Link className="block font-semibold hover:underline" to={'/report/' + iv.measurement.report_id}>
                        Measured {pct(iv.measurement.score)}{iv.mastery_before != null && ' (' + signed(iv.measurement.score - iv.mastery_before) + ')'}
                        {' · '}{new Date(iv.measurement.date).toLocaleDateString()}{iv.measurement.questions > 0 && ' · ' + iv.measurement.questions + ' questions'} · View report
                      </Link> : <p className="text-muted">Awaiting a same-topic recheck.</p>}
                    </div>
                  </li>
                ))}
              </ul>
            </Card>
          </div>
        </div>
      )}

      <InterventionModal key={logFor ? `${logFor.student_id}:${logFor.report_id}` : 'closed'} target={logFor} onClose={() => setLogFor(null)} onSaved={() => { setLogFor(null); a.reload() }} conceptName={conceptName} />
    </div>
  )
}

function Figure({ label, value, sub }: { label: string; value: React.ReactNode; sub?: string }) {
  return (
    <div className="min-w-0 rounded-xl bg-surface-2 p-3.5 ring-1 ring-inset ring-line">
      <p className="text-xs font-medium text-muted">{label}</p>
      <p className="mt-1 text-xl font-bold tabular">{value}</p>
      {sub && <p className="mt-0.5 text-xs text-muted">{sub}</p>}
    </div>
  )
}

function InterventionModal({ target, onClose, onSaved, conceptName }: {
  target: { student_id: string; student_name: string; report_id: string; concept: string } | null
  onClose: () => void
  onSaved: () => void
  conceptName: (id: string) => string
}) {
  const [observation, setObservation] = useState('')
  const [action, setAction] = useState('')
  // The component is re-created for each student (see the key where it is used), so nothing carries over.
  const [concept, setConcept] = useState(target?.concept ?? '')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  if (!target) return null
  const c = concept.trim()

  async function save() {
    setBusy(true)
    setError(null)
    try {
      await post('/teacher/interventions', { student_id: target!.student_id, concept_id: c, report_id: target!.report_id, observation, action_taken: action || undefined, recommended_module_id: `mod_${c}` })
      setObservation('')
      setAction('')
      onSaved()
    } catch (e) {
      setError(e instanceof ApiError ? e.message : 'Could not save')
    } finally {
      setBusy(false)
    }
  }

  return (
    <Modal open onClose={onClose} title={`Log support for ${target.student_name}`}>
      <div className="space-y-3">
        <Input label="Concept" value={concept} onChange={(e) => setConcept(e.target.value)} hint={c ? conceptName(c) : 'Which concept is this about?'} />
        <Textarea label="What did you observe?" value={observation} onChange={(e) => setObservation(e.target.value)} />
        <Input label="Action taken (optional)" value={action} onChange={(e) => setAction(e.target.value)} />
        {error && <Alert tone="error">{error}</Alert>}
      </div>
      <ModalActions className="mt-5">
        <Button variant="secondary" onClick={onClose}>Cancel</Button>
        <Button loading={busy} disabled={!observation.trim() || !c} onClick={save}>Save</Button>
      </ModalActions>
    </Modal>
  )
}
