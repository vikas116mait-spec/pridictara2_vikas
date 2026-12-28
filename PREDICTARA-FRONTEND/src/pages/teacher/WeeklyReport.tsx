import { useSubjectOptions } from '../../lib/useSubjectOptions'
import { ArrowLeft, Printer } from 'lucide-react'
import { useState } from 'react'
import { Link } from 'react-router-dom'
import { Button, Card, EmptyState, ErrorState, FilterBar, PageHeader, RiskBadge, Select, Spinner } from '../../components/ui'
import { qs } from '../../lib/api'
import { CLASS_LEVELS } from '../../lib/classes'
import { dateShort, pct } from '../../lib/format'
import { useApi } from '../../lib/hooks'
import { ClassPicker } from '../../components/ClassPicker'
import type { Chapter } from '../../lib/types'

interface ConceptCount { concept_id: string; concept_name: string; student_count: number }
interface StudentRow {
  student_id: string
  student_name: string
  diagnostics: number
  latest_report_id: string | null
  latest_accuracy: number | null
  accuracy_change: number | null
  risk_level: string | null
  open_gaps: number
  persistent_gaps: string[]
  modules_completed: number
  practice_attempts: number
  practice_accuracy: number | null
}
interface Weekly {
  week_start: string
  week_end: string
  subject: string | null
  grade: number | null
  chapter: { id: string; name: string } | null
  summary: {
    diagnostics: number
    diagnostics_previous_week: number
    retakes: number
    students_active: number
    avg_accuracy: number | null
    avg_accuracy_previous_week: number | null
    students_improved: number
    students_declined: number
    modules_completed: number
    practice_attempts: number
    practice_accuracy: number | null
    interventions_logged: number
  }
  new_gaps: ConceptCount[]
  gaps_closed: ConceptCount[]
  needs_attention: StudentRow[]
  students: StudentRow[]
  interventions: { id: string; student_name: string; teacher_name: string; concept_id: string; observation: string; action_taken: string | null; created_at: string }[]
}

const signed = (v: number | null) => (v == null ? '—' : `${v > 0 ? '+' : ''}${Math.round(v * 100)} pts`)

export default function WeeklyReport() {
  const [offset, setOffset] = useState(0)
  const { subjects } = useSubjectOptions()
  const [subject, setSubject] = useState('all')
  const [grade, setGrade] = useState(0)
  const [chapterId, setChapterId] = useState('all')
  const [classId, setClassId] = useState('')
  const chapters = useApi<{ chapters: Chapter[] }>(grade && subject !== 'all' ? `/knowledge-graph/chapters${qs({ class_level: grade, subject })}` : null, true)
  const chapter = chapters.data?.chapters.some((c) => c.id === chapterId) ? chapterId : 'all'
  const report = useApi<Weekly>(`/teacher/weekly-report${qs({ week_offset: offset, subject, grade: grade || undefined, chapter_id: chapter === 'all' ? undefined : chapter, class_id: classId || undefined })}`, true)
  const r = report.data

  return (
    <div>
      <PageHeader
        eyebrow="Teacher" title="Weekly progress report" subtitle="What the class did this week, who improved, and which gaps opened and closed."
        action={<><Link to="/teacher/analytics"><Button variant="secondary" icon={ArrowLeft}>Class analytics</Button></Link><Button icon={Printer} onClick={() => window.print()} disabled={!r}>Print</Button></>}
      />
      <FilterBar>
        <div className="sm:w-48"><Select label="Week" value={offset} onChange={(e) => setOffset(Number(e.target.value))}>
          <option value={0}>This week</option><option value={1}>Last week</option>
          {[2, 3, 4, 5, 6, 7].map((w) => <option key={w} value={w}>{w} weeks ago</option>)}
        </Select></div>
        <ClassPicker value={classId} onChange={setClassId} className="sm:w-48" />
        <div className="sm:w-44"><Select label="Subject" value={subject} onChange={(e) => { setChapterId('all'); setSubject(e.target.value) }}><option value="all">All subjects</option>{subjects.map(s => <option key={s}>{s}</option>)}</Select></div>
        <div className="sm:w-36"><Select label="Grade" value={grade} onChange={(e) => { setChapterId('all'); setGrade(Number(e.target.value)) }}><option value={0}>All grades</option>{CLASS_LEVELS.map((g) => <option key={g} value={g}>Grade {g}</option>)}</Select></div>
        <div className="col-span-2 sm:w-64"><Select label="Chapter" value={chapter} onChange={(e) => setChapterId(e.target.value)} disabled={!chapters.data}>
          <option value="all">{chapters.data ? 'All chapters' : 'Pick a subject and grade first'}</option>
          {chapters.data?.chapters.map((c) => <option key={c.id} value={c.id}>Ch {c.number}: {c.name}</option>)}
        </Select></div>
      </FilterBar>

      {report.loading && !r ? <Spinner /> : report.error ? <ErrorState error={report.error} onRetry={report.reload} /> : r && (
        <Card className="print-area space-y-8 p-5 sm:p-8">
          <div>
            <h2 className="text-xl font-semibold">Weekly progress report</h2>
            <p className="mt-1 text-sm text-muted">Student changes compare the same grade, subject and selection. A gap stays open until a reassessment meets the topic target with at least three independently timed answers without hints.</p>
            <p className="mt-1 text-sm text-muted">
              {dateShort(r.week_start)} – {dateShort(r.week_end)}
              {r.subject && ` · ${r.subject}`}{r.grade ? ` · Grade ${r.grade}` : ''}{r.chapter && ` · ${r.chapter.name}`}
            </p>
          </div>

          <div className="grid grid-cols-2 gap-3 sm:gap-4 lg:grid-cols-4">
            <Figure label="Diagnostics" value={r.summary.diagnostics} sub={`${r.summary.diagnostics_previous_week} the week before · ${r.summary.retakes} retake${r.summary.retakes === 1 ? '' : 's'}`} />
            <Figure label="Average accuracy" value={pct(r.summary.avg_accuracy)} sub={r.summary.avg_accuracy_previous_week == null ? 'No diagnostics the week before' : `${pct(r.summary.avg_accuracy_previous_week)} the week before`} />
            <Figure label="Students active" value={r.summary.students_active} sub={`${r.summary.students_improved} improved · ${r.summary.students_declined} declined`} />
            <Figure label="Modules completed" value={r.summary.modules_completed} sub={`${r.summary.practice_attempts} practice answers${r.summary.practice_accuracy == null ? '' : ` · ${pct(r.summary.practice_accuracy)} correct`}`} />
          </div>

          {r.summary.students_active === 0 ? (
            <EmptyState icon={Printer} title="Nothing recorded this week">No diagnostics, practice or completed modules in this period for these filters.</EmptyState>
          ) : (
            <>
              <div className="grid grid-cols-1 gap-8 md:grid-cols-2">
                <ConceptList title="New gaps this week" empty="No new gaps." rows={r.new_gaps} />
                <ConceptList title="Gaps closed this week" empty="No gaps closed yet." rows={r.gaps_closed} />
              </div>

              {r.needs_attention.length > 0 && (
                <section className="avoid-break">
                  <h3 className="text-sm font-semibold">Needs your attention</h3>
                  <ul className="mt-2 space-y-1.5 text-sm">
                    {r.needs_attention.map((s) => (
                      <li key={s.student_id}>
                        <span className="font-medium">{s.student_name}</span>
                        <span className="text-muted"> — {s.persistent_gaps.length ? `still open after practice: ${s.persistent_gaps.join(', ')}` : `${(s.risk_level ?? '').toLowerCase()} risk, ${s.open_gaps} open gap${s.open_gaps === 1 ? '' : 's'}`}</span>
                      </li>
                    ))}
                  </ul>
                </section>
              )}

              <section>
                <h3 className="text-sm font-semibold">Student by student</h3>
                <div className="-mx-5 mt-2 overflow-x-auto px-5 sm:mx-0 sm:px-0">
                  <table className="w-full min-w-[40rem] text-left text-sm">
                    <thead className="text-xs text-muted">
                      <tr className="border-b border-line-strong">{['Student', 'Diagnostics', 'Latest accuracy', 'Change', 'Open gaps', 'Modules done', 'Practice', 'Risk'].map((h) => <th key={h} className="whitespace-nowrap px-2 py-2 font-semibold">{h}</th>)}</tr>
                    </thead>
                    <tbody className="divide-y divide-line">
                      {r.students.map((s) => (
                        <tr key={s.student_id} className="avoid-break">
                          <td className="px-2 py-2"><Link to={s.latest_report_id ? `/report/${s.latest_report_id}` : `/students/${s.student_id}`} className="font-medium hover:underline">{s.student_name}</Link></td>
                          <td className="px-2 py-2 tabular">{s.diagnostics}</td>
                          <td className="px-2 py-2 tabular">{pct(s.latest_accuracy)}</td>
                          <td className="px-2 py-2 tabular">{signed(s.accuracy_change)}</td>
                          <td className="px-2 py-2 tabular">{s.open_gaps}</td>
                          <td className="px-2 py-2 tabular">{s.modules_completed}</td>
                          <td className="px-2 py-2 tabular">{s.practice_attempts ? `${s.practice_attempts} (${pct(s.practice_accuracy)})` : '—'}</td>
                          <td className="px-2 py-2"><RiskBadge level={s.risk_level} /></td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </section>

              <section className="avoid-break">
                <h3 className="text-sm font-semibold">Interventions logged ({r.summary.interventions_logged})</h3>
                {r.interventions.length === 0 ? <p className="mt-2 text-sm text-muted">None this week.</p> : (
                  <ul className="mt-2 space-y-1.5 text-sm">
                    {r.interventions.map((iv) => (
                      <li key={iv.id}><span className="font-medium">{iv.student_name}</span> <span className="text-muted">· {iv.teacher_name} · {dateShort(iv.created_at)} —</span> {iv.observation}{iv.action_taken ? ` (${iv.action_taken})` : ''}</li>
                    ))}
                  </ul>
                )}
              </section>
            </>
          )}
        </Card>
      )}
    </div>
  )
}

function Figure({ label, value, sub }: { label: string; value: React.ReactNode; sub?: string }) {
  return (
    <div className="min-w-0 rounded-xl bg-surface-2 p-3.5 ring-1 ring-inset ring-line">
      <p className="text-xs font-medium text-muted">{label}</p>
      <p className="mt-1 text-2xl font-bold tabular">{value}</p>
      {sub && <p className="mt-0.5 text-xs text-muted">{sub}</p>}
    </div>
  )
}

function ConceptList({ title, empty, rows }: { title: string; empty: string; rows: ConceptCount[] }) {
  return (
    <section className="avoid-break">
      <h3 className="text-sm font-semibold">{title}</h3>
      {rows.length === 0 ? <p className="mt-2 text-sm text-muted">{empty}</p> : (
        <ul className="mt-2 space-y-1 text-sm">
          {rows.map((c) => <li key={c.concept_id} className="flex justify-between gap-3"><span>{c.concept_name}</span><span className="tabular text-muted">{c.student_count} student{c.student_count === 1 ? '' : 's'}</span></li>)}
        </ul>
      )}
    </section>
  )
}
