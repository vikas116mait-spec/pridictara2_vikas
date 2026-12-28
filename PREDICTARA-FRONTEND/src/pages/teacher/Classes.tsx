import { ChapterScope, type Coverage } from '../../components/ChapterScope'
import Roster from './Roster'
import clsx from 'clsx'
import {
  ArrowLeft,
  ArrowRight,
  BookOpenCheck,
  Brain,
  CalendarClock,
  Copy,
  Eye,
  MessageSquare,
  Pencil,
  Plus,
  RefreshCw,
  Send,
  Trash2,
  UserMinus,
  KeyRound,
  UserPlus,
  Users,
  School,
  Sparkles,
} from 'lucide-react'
import { useState, type FormEvent } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { Alert, Avatar, Button, Card, CardHeader, EmptyState, ErrorState, IconChip, Input, Modal, ModalActions, PageHeader, Pill, ProgressBar, Select, Spinner, StatusBadge, Textarea } from '../../components/ui'
import { ApiError, del, post, put, qs } from '../../lib/api'
import { useTutor } from '../../components/Tutor'
import { FamilyCodeModal } from '../../components/FamilyCode'
import { useAuth } from '../../lib/auth'
import { dateShort, pct, timeAgo } from '../../lib/format'
import { useApi } from '../../lib/hooks'
import type { AssignmentKind, AssignmentStatus, Chapter, ClassAssignment, ClassDetail, ClassInfo, Topic, UserSummary } from '../../lib/types'

const errText = (e: unknown, fallback: string) => (e instanceof ApiError ? e.message : fallback)

// -------------------------------------------------------------
// List of classes
// -------------------------------------------------------------
function ClassHelp({ info }: { info?: ClassInfo }) {
  const tutor = useTutor()
  return (
    <Button variant="secondary" icon={Sparkles} onClick={() => tutor.open({
      class_help: true, class_id: info?.id,
      question_title: info ? `Grade ${info.grade_level} · ${info.subject}` : 'Class setup',
    })}>Ask Gemini</Button>
  )
}

export function ClassesPage() {
  const isAdmin = useAuth().user?.role === 'ADMIN'
  const { data, error, loading, reload } = useApi<{ classes: ClassInfo[] }>('/classes')
  const [creating, setCreating] = useState(false)
  const navigate = useNavigate()

  if (loading && !data) return <Spinner />
  if (error) return <ErrorState error={error} onRetry={reload} />
  const classes = data?.classes ?? []

  return (
    <div>
      <PageHeader eyebrow={isAdmin ? 'Admin' : 'Teacher'} title={isAdmin ? 'Classes' : 'My classes'}
        subtitle={isAdmin ? 'Assign a subject teacher, then enrol students in each class.' : 'Set work, review results and contact families in your assigned classes.'}
        action={<><ClassHelp />{isAdmin && <Button icon={Plus} onClick={() => setCreating(true)}>New class</Button>}</>} />
      {classes.length === 0 ? (
        <Card><EmptyState icon={School} title={isAdmin ? 'No classes yet' : 'No classes assigned'}
          action={isAdmin ? <Button icon={Plus} onClick={() => setCreating(true)}>Create your first class</Button> : undefined}>
          {isAdmin ? 'Create a Mathematics or Science class and choose its teacher.' : 'Ask your admin to assign you a Mathematics or Science class. Its enrolled students will appear here.'}
        </EmptyState></Card>
      ) : (
        <div className="grid grid-cols-1 gap-4 md:grid-cols-2 xl:grid-cols-3">
          {classes.map((c) => (
            <Link key={c.id} to={`/teacher/classes/${c.id}`} className="group block rounded-2xl">
              <Card className="h-full p-5 transition group-hover:-translate-y-0.5 group-hover:border-line-strong group-hover:shadow-raised">
                <div className="flex items-start gap-3">
                  <span className="grid size-11 shrink-0 place-items-center rounded-xl bg-gradient-to-br from-brand-500 to-violet-600 font-semibold text-white shadow-sm">{c.name.slice(0, 2).toUpperCase()}</span>
                  <div className="min-w-0 flex-1">
                    <p className="truncate font-semibold">{c.name}</p>
                    <p className="text-sm text-muted">Grade {c.grade_level} · {c.subject}</p>
                  </div>
                  <span className="grid size-8 shrink-0 place-items-center rounded-full bg-surface-3 text-muted transition group-hover:bg-brand-600 group-hover:text-white"><ArrowRight className="size-4" /></span>
                </div>
                <div className="mt-4 flex flex-wrap gap-2">
                  <Pill tone="brand"><Users className="mr-1 size-3" />{c.student_count} student{c.student_count === 1 ? '' : 's'}</Pill>
                  <Pill>{c.teacher_name ?? 'No teacher assigned'}{c.mine && ' (you)'}</Pill>
                  {c.join_code && <Pill className="font-mono">Code {c.join_code}</Pill>}
                </div>
              </Card>
            </Link>
          ))}
        </div>
      )}
      {(isAdmin || classes.length > 0) && <Roster />}
      {isAdmin && creating && <ClassForm onClose={() => setCreating(false)} onSaved={(k) => navigate(`/teacher/classes/${k.id}`)} />}
    </div>
  )
}

function ClassForm({ existing, onClose, onSaved }: { existing?: ClassInfo; onClose: () => void; onSaved: (k: ClassInfo) => void }) {
  const { user } = useAuth()
  const isAdmin = user?.role === 'ADMIN'
  const [customName, setName] = useState(existing?.name)
  const [chosenGrade, setGrade] = useState(existing?.grade_level)
  const [chosenSubject, setSubject] = useState(existing?.subject)
  const [teacherId, setTeacherId] = useState(existing?.teacher_id ?? '')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const staff = useApi<UserSummary[]>(isAdmin ? '/auth/users' : null)
  const subjects = useApi<{
    classes: { class_level: number; subjects: string[] }[]
    curricula?: { class_level: number; subject: string; chapters_count: number }[]
    default?: { class_level: number; subject: string }
  }>('/curriculum/classes-and-subjects')
  const options = subjects.data?.classes.map(c => ({
    ...c, subjects: c.subjects.filter(s => ['Mathematics', 'Science'].includes(s)),
  })).filter(c => c.subjects.length) ?? []
  // Preserve an existing class even if its curriculum has since been retired.
  const grades = options.map((c) => c.class_level)
  if (existing && !grades.includes(existing.grade_level)) grades.unshift(existing.grade_level)
  const preferred = subjects.data?.default
  const grade = chosenGrade ?? (preferred && grades.includes(preferred.class_level) ? preferred.class_level : grades[0])
  const subjectList = [...(options.find((c) => c.class_level === grade)?.subjects ?? [])]
  if (existing && existing.grade_level === grade && !subjectList.includes(existing.subject)) subjectList.unshift(existing.subject)
  const preferredSubject = chosenSubject ?? preferred?.subject ?? 'Mathematics'
  const subject = subjectList.includes(preferredSubject) ? preferredSubject : subjectList[0]
  const teachers = (staff.data ?? []).filter(u => u.role === 'TEACHER'
    && (!existing || u.school_id === existing.school_id)
    && (u.teaching_subjects ?? []).every(s => s === subject))
  const hasTeacher = teachers.some(t => t.id === teacherId)
  const ready = Boolean(grade && subject && !subjects.loading && !subjects.error)
  const name = customName ?? (ready ? `Grade ${grade} ${subject}` : '')
  const curriculum = subjects.data?.curricula?.find((c) => c.class_level === grade && c.subject === subject)

  async function submit(e: FormEvent) {
    e.preventDefault()
    if (!ready || !hasTeacher || !name.trim() || busy) return
    setBusy(true)
    setError(null)
    const body = { name: name.trim(), grade_level: grade, subject, teacher_id: teacherId }
    try {
      const res = existing
        ? await put<{ class: ClassInfo }>(`/classes/${existing.id}`, body)
        : await post<{ class: ClassInfo }>('/classes', body)
      onSaved(res.class)
      onClose()
    } catch (err) {
      setError(errText(err, 'Could not save the class'))
      setBusy(false)
    }
  }

  return (
    <Modal open onClose={onClose} title={existing ? 'Edit class' : 'New class'}>
      <form onSubmit={submit} className="space-y-3">
        {subjects.loading ? <p role="status" className="text-sm text-muted">Loading grades and subjects…</p>
          : subjects.error ? <ErrorState error={subjects.error} onRetry={subjects.reload} />
          : !ready ? <ErrorState error={{ message: 'No curriculum is available. Ask your administrator to enable a grade and subject.' }} onRetry={subjects.reload} />
          : <>
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
              <Select label="Grade" disabled={!!existing} value={grade} onChange={(e) => {
                const next = Number(e.target.value)
                setGrade(next)
                setTeacherId('')
                setSubject(options.find((c) => c.class_level === next)?.subjects.includes(subject) ? subject : undefined)
              }}>
                {grades.map((g) => <option key={g} value={g}>Grade {g}</option>)}
              </Select>
              <Select label="Subject" disabled={!!existing} value={subject} onChange={(e) => { setSubject(e.target.value); setTeacherId('') }}>
                {subjectList.map((s) => <option key={s}>{s}</option>)}
              </Select>
            </div>
            <Input label="Class name" placeholder="For example, 6A Maths" required maxLength={100} value={name} onChange={(e) => setName(e.target.value)} />
            {!existing && <p className="text-sm text-muted" aria-live="polite">
              {curriculum && curriculum.chapters_count > 0 && `${curriculum.chapters_count} chapters available. `}
              You can change the name or add a section. You’ll get a join code after creation.
            </p>}
          </>}
        {staff.error ? <ErrorState error={staff.error} onRetry={staff.reload} /> : <>
          <Select label="Class teacher" required value={hasTeacher ? teacherId : ''} onChange={(e) => setTeacherId(e.target.value)}>
            <option value="">{staff.loading ? 'Loading teachers…' : 'Choose a teacher'}</option>
            {teachers.map(t => <option key={t.id} value={t.id}>{t.full_name} · {t.teaching_subjects?.join(', ') || 'Unassigned'}</option>)}
          </Select>
          <p className="text-sm text-muted">
            {existing && hasTeacher && existing.teacher_id !== teacherId
              ? 'Saving transfers access to the new teacher and changes the join code.'
              : 'Each teacher teaches one subject and can manage several classes.'}
            {!staff.loading && teachers.length === 0 && <> <Link to="/admin/users" className="font-semibold underline">Add a teacher in Users</Link></>}
          </p>
        </>}
        {error && <Alert tone="error">{error}</Alert>}
        <ModalActions className="mt-2">
          <Button type="button" variant="secondary" onClick={onClose}>Cancel</Button>
          <Button type="submit" loading={busy} disabled={!ready || !name.trim() || !hasTeacher}>{existing ? 'Save' : 'Create class'}</Button>
        </ModalActions>
      </form>
    </Modal>
  )
}

// -------------------------------------------------------------
// One class
// -------------------------------------------------------------
type Dialog = null | 'edit' | 'delete' | 'add' | 'assign' | 'message' | 'progress'

export function ClassDetailPage() {
  const isAdmin = useAuth().user?.role === 'ADMIN'
  const { classId } = useParams()
  const navigate = useNavigate()
  const { data, error, loading, reload } = useApi<ClassDetail>(`/classes/${classId}`)
  const [dialog, setDialog] = useState<Dialog>(null)
  const [notice, setNotice] = useState<string | null>(null)
  const [codeBusy, setCodeBusy] = useState(false)
  const [savingWeekly, setSavingWeekly] = useState(false)
  const [copied, setCopied] = useState(false)
  const [codeFor, setCodeFor] = useState<string | null>(null)

  if (loading && !data) return <Spinner />
  if (error) return <ErrorState error={error} onRetry={reload} />
  if (!data) return null
  const k = data.class
  const close = () => setDialog(null)
  const done = (msg?: string) => { close(); if (msg) setNotice(msg); reload() }

  async function toggleWeekly() {
    setSavingWeekly(true)
    try {
      await put('/classes/' + k.id, { weekly_summaries: !k.weekly_summaries })
      await reload()
    } catch (e) { setNotice(errText(e, 'Could not update weekly summaries')) }
    finally { setSavingWeekly(false) }
  }

  async function newCode() {
    setCodeBusy(true)
    try { await post(`/classes/${k.id}/code`); reload() } finally { setCodeBusy(false) }
  }
  async function copyCode() {
    if (!k.join_code) return
    await navigator.clipboard?.writeText(k.join_code).catch(() => undefined)
    setCopied(true)
    setTimeout(() => setCopied(false), 1500)
  }
  async function removeStudent(id: string, name: string) {
    if (!confirm(`Remove ${name} from ${k.name}? Their account and results stay. Other students will need a new join code to join.`)) return
    try { await del(`/classes/${k.id}/students/${id}`); reload() } catch (e) { setNotice(errText(e, 'Could not remove the student')) }
  }

  return (
    <div>
      <Link to="/teacher/classes" className="-ml-2 mb-3 inline-flex min-h-9 items-center gap-1 rounded-lg px-2 text-sm font-medium text-muted transition hover:bg-surface-3 hover:text-ink"><ArrowLeft className="size-4" /> All classes</Link>
      <PageHeader eyebrow={`Grade ${k.grade_level} · ${k.subject}`} title={k.name}
        subtitle={k.teacher_name ? `Class teacher: ${k.teacher_name}` : 'Use Edit to assign a teacher and enable the join code.'}
        action={
          <>
            <ClassHelp info={k} />
            <Button variant="secondary" icon={MessageSquare} onClick={() => setDialog('message')} disabled={data.students.length === 0}>Message parents</Button>
            <Button variant="secondary" icon={Send} onClick={() => setDialog('progress')} disabled={data.students.length === 0}>Send progress update</Button>
            {isAdmin && <Button variant="ghost" icon={Pencil} onClick={() => setDialog('edit')}>Edit</Button>}
          </>
        } />
      {notice && <div className="mb-4"><Alert tone="success">{notice}</Alert></div>}

      <div className="grid grid-cols-1 gap-6 xl:grid-cols-[minmax(0,1fr)_22rem]">
        <div className="space-y-6">
          {/* Roster */}
          <Card>
            <CardHeader icon={Users} title={`Students (${data.students.length})`} subtitle="Latest skill-check score and how much of the set work is done."
              action={isAdmin ? <Button size="sm" icon={UserPlus} onClick={() => setDialog('add')}>Add students</Button> : undefined} />
            {data.students.length === 0 ? (
              <EmptyState icon={UserPlus} title="No students yet">{isAdmin ? 'Add students from this grade or share the join code.' : 'Share the join code or ask your admin to enrol students.'}</EmptyState>
            ) : (
              <div className="mt-4 overflow-x-auto">
                <table className="w-full min-w-[44rem] text-sm">
                  <thead className="bg-surface-2 text-left text-xs uppercase tracking-wide text-muted">
                    <tr className="border-b border-line">
                      <th className="px-5 py-2 font-medium">Student</th>
                      <th className="px-3 py-2 font-medium">Latest score</th>
                      <th className="px-3 py-2 font-medium">Topics to work on</th>
                      <th className="px-3 py-2 font-medium">Set work done</th>
                      <th className="px-3 py-2 font-medium">Last check</th>
                      <th className="px-5 py-2" />
                    </tr>
                  </thead>
                  <tbody>
                    {data.students.map((s) => (
                      <tr key={s.id} className="border-b border-line last:border-0">
                        <td className="px-5 py-3"><div className="flex items-center gap-3"><Avatar name={s.full_name} size="sm" /><div className="min-w-0"><Link to={`/students/${s.id}`} className="whitespace-nowrap font-semibold hover:underline">{s.full_name}</Link><p className="whitespace-nowrap text-xs text-muted">{s.skill_checks} skill check{s.skill_checks === 1 ? '' : 's'}</p></div></div></td>
                        <td className="px-3 py-3 tabular">{s.latest_report_id ? <Link to={`/report/${s.latest_report_id}`} className="hover:underline">{pct(s.latest_accuracy)}</Link> : '—'}</td>
                        <td className="px-3 py-3">{s.latest_report_id ? (s.weak_topics === 0 ? <StatusBadge status="good" label="None" /> : <StatusBadge status={s.weak_topics > 2 ? 'serious' : 'warning'} label={String(s.weak_topics)} />) : '—'}</td>
                        <td className="px-3 py-3 tabular">{s.assignments_total ? s.assignments_done + ' of ' + s.assignments_total : '—'}</td>
                        <td className="px-3 py-3 text-muted">{s.last_active ? timeAgo(s.last_active) : 'Not yet'}</td>
                        <td className="px-5 py-3">
                          <div className="flex justify-end gap-1">
                            <button type="button" onClick={() => setCodeFor(s.id)} title="Family code for parents" aria-label={`Family code for ${s.full_name}'s parents`} className="grid size-9 place-items-center rounded-lg text-muted transition hover:bg-surface-3 hover:text-ink"><KeyRound className="size-4" /></button>
                            <Link to={`/messages?student=${s.id}`} title="Message parents" aria-label={`Message ${s.full_name}'s parents`} className="grid size-9 place-items-center rounded-lg text-muted transition hover:bg-surface-3 hover:text-ink"><MessageSquare className="size-4" /></Link>
                            {isAdmin && <button type="button" onClick={() => removeStudent(s.id, s.full_name)} title="Remove from class" aria-label={`Remove ${s.full_name}`} className="grid size-9 place-items-center rounded-lg text-muted transition hover:bg-red-50 hover:text-red-700 dark:hover:bg-red-500/10 dark:hover:text-red-300"><UserMinus className="size-4" /></button>}
                          </div>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </Card>

          {/* Assignments */}
          <Card className="pb-5">
            <CardHeader icon={CalendarClock} title="Set work" subtitle="Ticks itself off when a student finishes the skill check or lesson."
              action={k.can_manage ? <Button size="sm" icon={Plus} onClick={() => setDialog('assign')}>Set work</Button> : undefined} />
            {data.assignments.length === 0 ? (
              <EmptyState icon={CalendarClock} title="Nothing set yet">Set a skill check on a chapter, or a lesson on one topic.</EmptyState>
            ) : (
              <ul className="mt-4 space-y-3 px-5">
                {data.assignments.map((a) => <AssignmentRow key={a.id} a={a} students={data.students} canManage={k.can_manage} onChanged={reload} />)}
              </ul>
            )}
          </Card>
        </div>

        {/* Join code */}
        <div className="space-y-6">
          {k.can_manage && typeof k.weekly_summaries === 'boolean' && <Card className="p-5">
            <p className="font-semibold">Weekly parent summaries</p>
            <p className="mt-2 text-sm text-muted">Each Monday, linked families with newly released reports get a summary in Messages. Only results released while enabled are included. Week ends Sunday night in India.</p>
            <Button className="mt-3" variant="secondary" size="sm" loading={savingWeekly} onClick={toggleWeekly}>
              {k.weekly_summaries ? 'Turn off weekly summaries' : 'Turn on weekly summaries'}
            </Button>
          </Card>}
          {k.join_code && (
            <Card className="p-5">
              <p className="text-sm font-medium">Join code</p>
              <p className="mt-1 text-sm text-muted">Students in this grade enter the code on Home to join your class.</p>
              <div className="mt-4 flex items-center gap-2">
                <span className="min-w-0 flex-1 rounded-xl bg-gradient-to-br from-brand-50 to-violet-50 py-3 text-center font-mono text-2xl font-bold tracking-[0.3em] text-brand-800 ring-1 ring-inset ring-brand-500/20 dark:from-brand-500/15 dark:to-violet-500/10 dark:text-brand-100">{k.join_code}</span>
                <Button variant="secondary" size="sm" icon={Copy} onClick={copyCode}>{copied ? 'Copied' : 'Copy'}</Button>
              </div>
              {k.can_manage && <Button variant="ghost" size="sm" className="mt-2" icon={RefreshCw} loading={codeBusy} onClick={newCode}>Make a new code</Button>}
            </Card>
          )}
          {isAdmin && (
            <Card className="p-5">
              <p className="text-sm font-medium">Delete class</p>
              <p className="mt-1 text-sm text-muted">Students keep their accounts and results. The set work for this class is removed.</p>
              <Button variant="secondary" size="sm" className="mt-3" icon={Trash2} onClick={() => setDialog('delete')}>Delete this class</Button>
            </Card>
          )}
        </div>
      </div>

      {codeFor && <FamilyCodeModal studentId={codeFor} staff onClose={() => setCodeFor(null)} />}
      {dialog === 'edit' && <ClassForm existing={k} onClose={close} onSaved={() => done('Class updated.')} />}
      {dialog === 'delete' && <DeleteClass k={k} onClose={close} onDeleted={() => navigate('/teacher/classes')} />}
      {dialog === 'add' && <AddStudents schoolClass={k} onClose={close} onDone={done} />}
      {dialog === 'assign' && <AssignForm k={k} students={data.students} onClose={close} onDone={done} />}
      {dialog === 'message' && <ClassMessage k={k} count={data.students.length} onClose={close} onDone={done} />}
      {dialog === 'progress' && <ProgressUpdate k={k} count={data.students.length} onClose={close} onDone={done} />}
    </div>
  )
}

const STATUS_LABEL: Record<AssignmentStatus, { status: 'good' | 'warning' | 'neutral'; label: string }> = {
  done: { status: 'good', label: 'Done' },
  started: { status: 'warning', label: 'Started' },
  not_started: { status: 'neutral', label: 'Not started' },
}

function AssignmentRow({ a, students, canManage, onChanged }: { a: ClassAssignment; students: ClassDetail['students']; canManage: boolean; onChanged: () => void }) {
  const [open, setOpen] = useState(false)
  const Icon = a.kind === 'lesson' ? BookOpenCheck : Brain
  const assigned = students.filter(s => Object.hasOwn(a.by_student, s.id))
  const notDone = assigned.filter((s) => a.by_student[s.id] !== 'done')

  async function remove() {
    if (!confirm(`Remove "${a.title}"? Students will no longer see it.`)) return
    await del(`/assignments/${a.id}`).catch(() => undefined)
    onChanged()
  }

  return (
    <li className="rounded-xl border border-line p-4">
      <div className="flex flex-wrap items-start gap-3">
        <IconChip icon={Icon} tone={a.kind === 'lesson' ? 'aqua' : 'brand'} />
        <div className="min-w-0 flex-1 basis-48">
          <p className="font-semibold">{a.title}</p>
          <div className="mt-1 flex flex-wrap gap-2">
            <Pill>{a.kind === 'lesson' ? 'Lesson' : 'Skill check'}</Pill>
            <Pill>{a.targeted ? 'Selected students' : 'Whole class'}</Pill>
            {a.due_at && <Pill tone={a.overdue && a.done < a.students ? 'danger' : 'neutral'}>Due {dateShort(a.due_at)}{a.overdue ? ' (past)' : ''}</Pill>}
          </div>
          {a.note && <p className="mt-2 text-sm text-muted">“{a.note}”</p>}
        </div>
        <div className="w-full shrink-0 sm:w-40 sm:text-right">
          <p className="text-sm tabular"><strong>{a.done}</strong> of {a.students} done</p>
          <ProgressBar value={a.students ? a.done / a.students : 0} className="mt-1.5" color="var(--status-good)" label={`${a.title} done`} />
        </div>
      </div>
      <div className="mt-3 flex items-center justify-between">
        <button type="button" onClick={() => setOpen((o) => !o)} className="min-h-9 text-sm font-semibold text-brand-700 hover:underline dark:text-brand-300" aria-expanded={open}>
          {open ? 'Hide students' : notDone.length ? `Who hasn't finished (${notDone.length})` : 'See students'}
        </button>
        {canManage && <button type="button" onClick={remove} className="grid size-9 place-items-center rounded-lg text-muted transition hover:bg-red-50 hover:text-red-700 dark:hover:bg-red-500/10 dark:hover:text-red-300" aria-label={`Remove ${a.title}`} title="Remove"><Trash2 className="size-4" /></button>}
      </div>
      {open && (
        <ul className="mt-3 grid grid-cols-1 gap-2 sm:grid-cols-2">
          {assigned.map((s) => {
            const st = STATUS_LABEL[a.by_student[s.id] ?? 'not_started']
            return <li key={s.id} className="flex items-center justify-between gap-2 rounded-lg bg-surface-2 px-3 py-2 text-sm"><span className="truncate">{s.full_name}</span><StatusBadge status={st.status} label={st.label} /></li>
          })}
        </ul>
      )}
    </li>
  )
}

function DeleteClass({ k, onClose, onDeleted }: { k: ClassInfo; onClose: () => void; onDeleted: () => void }) {
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  async function go() {
    setBusy(true)
    try { await del(`/classes/${k.id}`); onDeleted() } catch (e) { setError(errText(e, 'Could not delete the class')); setBusy(false) }
  }
  return (
    <Modal open onClose={onClose} title={`Delete ${k.name}?`}>
      <p className="text-sm text-muted">The {k.student_count} student{k.student_count === 1 ? '' : 's'} keep their accounts, results and messages. Only the class and its set work go.</p>
      {error && <div className="mt-3"><Alert tone="error">{error}</Alert></div>}
      <ModalActions className="mt-5"><Button variant="secondary" onClick={onClose}>Cancel</Button><Button variant="danger" icon={Trash2} loading={busy} onClick={go}>Delete class</Button></ModalActions>
    </Modal>
  )
}

function AddStudents({ schoolClass, onClose, onDone }: { schoolClass: ClassInfo; onClose: () => void; onDone: (msg: string) => void }) {
  const classId = schoolClass.id
  const [section, setSection] = useState('')
  const { data, error, loading } = useApi<{ students: UserSummary[] }>(`/classes/${classId}/candidates`)
  const [picked, setPicked] = useState<Set<string>>(new Set())
  const [filter, setFilter] = useState('')
  const [busy, setBusy] = useState(false)
  const [saveError, setSaveError] = useState<string | null>(null)
  const all = data?.students ?? []
  const sections = [...new Set(all.map(s => s.section).filter(Boolean) as string[])].sort()
  const shown = all.filter(s => (!section || s.section === section)).filter((s) => `${s.full_name} ${s.email} ${s.section ?? ''}`.toLowerCase().includes(filter.toLowerCase()))
  const toggle = (id: string) => setPicked((p) => { const n = new Set(p); if (n.has(id)) n.delete(id); else n.add(id); return n })

  async function save() {
    setBusy(true)
    try {
      const res = await post<{ message: string }>(`/classes/${classId}/students`, { student_ids: [...picked] })
      onDone(res.message)
    } catch (e) { setSaveError(errText(e, 'Could not add the students')); setBusy(false) }
  }

  return (
    <Modal open onClose={onClose} title="Add students">
      {loading && !data ? <Spinner /> : error ? <Alert tone="error">{error.message}</Alert> : all.length === 0 ? (
        <p className="text-sm text-muted">No other students are available in Grade {schoolClass.grade_level}.</p>
      ) : (
        <>
          <p className="mb-2 text-sm">{schoolClass.name} · {schoolClass.subject} · {schoolClass.teacher_name || 'No teacher assigned'}</p>
          <Select label="Section" value={section} onChange={e => setSection(e.target.value)}>
            <option value="">All sections</option>{sections.map(s => <option key={s}>{s}</option>)}
          </Select>
          <Input placeholder="Search by name or section" value={filter} onChange={(e) => setFilter(e.target.value)} aria-label="Search students" />
          <div className="mt-2 flex justify-between text-xs text-muted">
            <span>{picked.size} chosen</span>
            {picked.size > 0 && <button onClick={() => setPicked(new Set())}>Clear selection</button>}
            <button className="font-medium text-brand-700 hover:underline dark:text-brand-300" onClick={() => setPicked(new Set([...picked, ...shown.map((s) => s.id)]))}>Choose all shown</button>
          </div>
          {picked.size > 0 && <p className="mt-2 max-h-20 overflow-auto text-sm">Adding {all.filter(s => picked.has(s.id)).map(s => s.full_name).join(', ')}</p>}
          {!shown.length && <p className="mt-2 text-sm text-muted">No students match these filters.</p>}
          <ul className="mt-2 max-h-72 space-y-1 overflow-y-auto">
            {shown.map((s) => (
              <li key={s.id}>
                <label className={clsx('flex cursor-pointer items-center gap-3 rounded-lg px-3 py-2 text-sm', picked.has(s.id) ? 'bg-brand-50 dark:bg-brand-900/30' : 'hover:bg-surface-2')}>
                  <input type="checkbox" checked={picked.has(s.id)} onChange={() => toggle(s.id)} className="size-4 accent-[var(--color-brand-600)]" />
                  <span className="flex-1 truncate">{s.full_name}</span>
                  <span className="text-xs text-muted">Grade {s.grade_level}{s.section ? ` · ${s.section}` : ''}</span>
                </label>
              </li>
            ))}
          </ul>
        </>
      )}
      {saveError && <div className="mt-3"><Alert tone="error">{saveError}</Alert></div>}
      <ModalActions className="mt-5"><Button variant="secondary" onClick={onClose}>Cancel</Button><Button icon={UserPlus} loading={busy} disabled={picked.size === 0} onClick={save}>Add {picked.size || ''}</Button></ModalActions>
    </Modal>
  )
}

interface Options { chapters: Chapter[]; topics: Topic[] }

function AssignForm({ k, students, onClose, onDone }: { students: ClassDetail['students']; k: ClassInfo; onClose: () => void; onDone: (msg: string) => void }) {
  const options = useApi<Options>(`/onboarding/options${qs({ grade: k.grade_level, subject: k.subject })}`)
  const [coverage, setCoverage] = useState<Coverage>('one')
  const [picked, setPicked] = useState<string[]>([])
  const [targeted, setTargeted] = useState(false)
  const [recipients, setRecipients] = useState<string[]>([])
  const [kind, setKind] = useState<AssignmentKind>('skill_check')
  const [chapter, setChapter] = useState('')
  const [topic, setTopic] = useState('')
  const [title, setTitle] = useState('')
  const [note, setNote] = useState('')
  const [due, setDue] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const chapters = options.data?.chapters ?? []
  const chapterId = chapters.some((c) => c.id === chapter) ? chapter : chapters[0]?.id ?? ''
  const topics = (options.data?.topics ?? []).filter((t) => t.chapter_id === chapterId)
  // A skill check may cover the whole chapter (empty topic); a lesson is always one topic.
  const topicId = topics.some((t) => t.id === topic) ? topic : kind === 'lesson' ? topics[0]?.id ?? '' : ''
  const combined = kind === 'skill_check' && coverage !== 'one'
  const invalid = (targeted && !recipients.length) || (combined ? picked.length < 2 : !chapterId || (kind === 'lesson' && !topicId))
  const [today] = useState(() => new Date().toISOString().slice(0, 10))

  async function submit(e: FormEvent) {
    e.preventDefault()
    setBusy(true)
    setError(null)
    try {
      // An older API ignores extra JSON fields and would otherwise assign selected work to everyone.
      const endpoint = '/classes/' + k.id + '/assignments' + (targeted || combined ? '/scoped' : '')
      await post(endpoint, {
        kind,
        student_ids: targeted ? recipients : undefined,
        chapter_ids: combined ? picked : undefined,
        chapter_id: combined ? undefined : chapterId || undefined,
        concept_id: combined ? undefined : topicId || undefined,
        title: title.trim() || undefined,
        note: note.trim() || undefined,
        // The end of the chosen day, in the teacher's own time zone.
        due_at: due ? new Date(`${due}T23:59:00`).toISOString() : undefined,
      })
      onDone('Work set. Students will see it on their Home page.')
    } catch (err) {
      setError(errText(err, 'Could not set the work'))
      setBusy(false)
    }
  }

  return (
    <Modal open onClose={onClose} title={`Set work for ${k.name}`}>
      <form onSubmit={submit} className="space-y-4">
        <div className="grid grid-cols-2 gap-2">
          {([['skill_check', Brain, 'Skill check', 'Find out what they know'], ['lesson', BookOpenCheck, 'Lesson', 'Learn and practise one topic']] as const).map(([v, Icon, label, desc]) => (
            <button type="button" key={v} onClick={() => setKind(v)} aria-pressed={kind === v}
              className={clsx('rounded-xl border-2 p-3 text-left transition', kind === v ? 'border-brand-500 bg-brand-50/60 dark:bg-brand-900/20' : 'border-line hover:border-black/15')}>
              <Icon className="size-5 text-brand-600 dark:text-brand-300" />
              <p className="mt-1.5 text-sm font-semibold">{label}</p>
              <p className="text-xs text-muted">{desc}</p>
            </button>
          ))}
        </div>
        <Select label="Assign to" value={targeted ? 'selected' : 'all'} onChange={e => setTargeted(e.target.value === 'selected')}>
          <option value="all">Whole class</option>
          <option value="selected" disabled={!students.length}>Selected students ({recipients.length})</option>
        </Select>
        {targeted && <fieldset className="max-h-48 overflow-auto rounded-xl border border-line p-2">
          <legend className="px-1 text-xs font-semibold">Choose at least one student</legend>
          {students.map(s => <label key={s.id} className="flex min-h-11 items-center gap-3 px-2 text-sm">
            <input type="checkbox" checked={recipients.includes(s.id)}
              onChange={e => setRecipients(e.target.checked ? [...recipients, s.id] : recipients.filter(id => id !== s.id))} />
            {s.full_name}
          </label>)}
        </fieldset>}
        {kind === 'skill_check' && <ChapterScope chapters={chapters} value={coverage} selected={picked}
          onChange={(next, ids) => { setCoverage(next); setPicked(ids); setError(null) }} />}
        {!combined && <><Select label="Chapter" value={chapterId} onChange={(e) => { setChapter(e.target.value); setTopic('') }} disabled={!options.data}>
          {chapters.length === 0 && <option value="">{options.loading ? 'Loading…' : 'No chapters for this grade yet'}</option>}
          {chapters.map((c) => <option key={c.id} value={c.id}>Ch {c.number}: {c.name}</option>)}
        </Select>
        <Select label="Topic" value={topicId} onChange={(e) => setTopic(e.target.value)} disabled={!options.data || topics.length === 0}>
          {kind === 'skill_check' && <option value="">The whole chapter</option>}
          {kind === 'lesson' && topics.length === 0 && <option value="">No topics in this chapter yet</option>}
          {topics.map((t) => <option key={t.id} value={t.id}>{t.name}</option>)}
        </Select></>}
        <div className="grid grid-cols-2 gap-3">
          <Input label="Due (optional)" type="date" min={today} value={due} onChange={(e) => setDue(e.target.value)} />
          <Input label="Title (optional)" placeholder="Made for you" maxLength={200} value={title} onChange={(e) => setTitle(e.target.value)} />
        </div>
        <Textarea label="Note for students (optional)" rows={2} maxLength={2000} placeholder="For example: Do this before Friday's class." value={note} onChange={(e) => setNote(e.target.value)} />
        {error && <Alert tone="error">{error}</Alert>}
        <ModalActions className="mt-2">
          <Button type="button" variant="secondary" onClick={onClose}>Cancel</Button>
          <Button type="submit" icon={CalendarClock} loading={busy} disabled={invalid}>{targeted ? 'Assign to ' + recipients.length : 'Set work'}</Button>
        </ModalActions>
      </form>
    </Modal>
  )
}

function ClassMessage({ k, count, onClose, onDone }: { k: ClassInfo; count: number; onClose: () => void; onDone: (msg: string) => void }) {
  const [body, setBody] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  async function send() {
    setBusy(true)
    try {
      const res = await post<{ message: string }>(`/messages/class/${k.id}`, { body })
      onDone(res.message)
    } catch (e) { setError(errText(e, 'Could not send the message')); setBusy(false) }
  }
  return (
    <Modal open onClose={onClose} title={`Message the parents of ${k.name}`}>
      <p className="mb-3 text-sm text-muted">Each of the {count} student{count === 1 ? '' : 's'}' parents gets this in their Messages. They can reply to you.</p>
      <Textarea label="Message" rows={4} maxLength={2000} placeholder="For example: We start fractions next week. A few minutes of practice at home each day really helps." value={body} onChange={(e) => setBody(e.target.value)} autoFocus />
      {error && <div className="mt-3"><Alert tone="error">{error}</Alert></div>}
      <ModalActions className="mt-5"><Button variant="secondary" onClick={onClose}>Cancel</Button><Button icon={Send} loading={busy} disabled={!body.trim()} onClick={send}>Send to parents</Button></ModalActions>
    </Modal>
  )
}

function ProgressUpdate({ k, count, onClose, onDone }: { k: ClassInfo; count: number; onClose: () => void; onDone: (msg: string) => void }) {
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  async function send() {
    setBusy(true)
    try {
      const res = await post<{ message: string }>('/messages/progress', { class_id: k.id })
      onDone(res.message)
    } catch (e) { setError(errText(e, 'Could not send the updates')); setBusy(false) }
  }
  return (
    <Modal open onClose={onClose} title="Send a progress update">
      <p className="text-sm text-muted">Predictara writes a short update for each of the {count} student{count === 1 ? '' : 's'} from their last 7 days: practice done, lessons finished, strong and weak topics from their latest <em>reviewed</em> report, and any set work still to do. It goes to their parents' Messages.</p>
      <p className="mt-3 rounded-xl bg-surface-2 p-3 text-sm italic"><Eye className="mr-1 inline size-4" />Example: “This week Aarav answered 12 practice questions and finished 1 lesson. Latest skill check (18 Dec): 70% correct. Doing well in: Like Fractions. Needs practice in: Equivalent Fractions. Still to do: Skill check: Fractions, due 26 Dec.”</p>
      {error && <div className="mt-3"><Alert tone="error">{error}</Alert></div>}
      <ModalActions className="mt-5"><Button variant="secondary" onClick={onClose}>Cancel</Button><Button icon={Send} loading={busy} onClick={send}>Send {count} update{count === 1 ? '' : 's'}</Button></ModalActions>
    </Modal>
  )
}
