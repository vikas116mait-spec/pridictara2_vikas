import { AlertTriangle, CheckCircle2, Download, FileSpreadsheet, Upload, Users } from 'lucide-react'
import { useRef, useState } from 'react'
import { Alert, Button, Card, CardHeader, PageHeader, Pill, StatTile } from '../../components/ui'
import { api, ApiError } from '../../lib/api'

interface Row {
  row: number
  student_name: string
  grade: number | null
  section: string | null
  class_name: string | null
  student_email: string | null
  parent_name: string | null
  parent_email: string | null
  errors: string[]
  notes: string[]
  student_status?: 'new' | 'existing'
  parent_status?: 'new' | 'existing'
  login?: string
  password?: string
  family_code?: string
  parent_login?: string
  parent_password?: string
}
interface Result {
  dry_run: boolean
  summary: { rows: number; ready: number; problems: number; new_students: number; existing_students: number; new_parents: number; new_classes: string[] }
  rows: Row[]
}

const TEMPLATE_URL = `${(import.meta.env.VITE_API_URL ?? '').replace(/\/$/, '')}/api/v1/import/template`

function upload(file: File, dryRun: boolean) {
  const body = new FormData()
  body.append('file', file)
  body.append('dry_run', String(dryRun))
  return api<Result>('/admin/import/students', { method: 'POST', body })
}

/** The logins as a CSV that Excel opens (the BOM keeps Hindi names readable). */
function downloadLogins(rows: Row[]) {
  const head = ['Row', 'Student', 'Grade', 'Section', 'Class', 'Student login', 'Student password', 'Family code', 'Parent login', 'Parent password']
  const esc = (v: unknown) => `"${String(v ?? '').replace(/"/g, '""')}"`
  const lines = rows.filter((r) => !r.errors.length).map((r) => [r.row, r.student_name, r.grade, r.section, r.class_name, r.login,
    r.password ?? (r.student_status === 'existing' ? '(already had an account)' : ''), r.family_code, r.parent_login,
    r.parent_password ?? (r.parent_login ? '(already had an account)' : '')].map(esc).join(','))
  const blob = new Blob(['\ufeff' + [head.map(esc).join(','), ...lines].join('\r\n')], { type: 'text/csv;charset=utf-8' })
  const a = document.createElement('a')
  a.href = URL.createObjectURL(blob)
  a.download = `predictara-logins-${new Date().toISOString().slice(0, 10)}.csv`
  a.click()
  URL.revokeObjectURL(a.href)
}

export default function ImportStudents() {
  const input = useRef<HTMLInputElement>(null)
  const [file, setFile] = useState<File | null>(null)
  const [check, setCheck] = useState<Result | null>(null)
  const [done, setDone] = useState<Result | null>(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)

  async function pick(f: File | null) {
    setFile(f)
    setCheck(null)
    setDone(null)
    setError(null)
    if (!f) return
    setBusy(true)
    try { setCheck(await upload(f, true)) } catch (e) { setError(e instanceof ApiError ? e.message : 'Could not read the file') } finally { setBusy(false) }
  }

  async function save() {
    if (!file) return
    setBusy(true)
    setError(null)
    try { setDone(await upload(file, false)); setCheck(null) } catch (e) { setError(e instanceof ApiError ? e.message : 'Could not add the students') } finally { setBusy(false) }
  }

  const shown = done ?? check
  const problems = shown?.rows.filter((r) => r.errors.length) ?? []
  const good = shown?.rows.filter((r) => !r.errors.length) ?? []

  return (
    <div>
      <PageHeader eyebrow="Admin" title="Add students from Excel" subtitle="Upload your school's student list. Accounts, classes and parent links are made in one go." />

      <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
        <Card className="p-5 sm:p-6">
          <p className="flex items-center gap-2.5 font-semibold"><span className="grid size-7 place-items-center rounded-full bg-brand-600 text-sm font-bold text-white">1</span> Fill in the template</p>
          <p className="mt-1 text-sm text-muted">One row per student. Only <strong>Student name</strong> and <strong>Grade</strong> are needed. Use the exact class name for each subject. Create Science classes first. New classes from Excel start as Mathematics and need a teacher assigned in Classes. Include a parent email to create a parent account.</p>
          <a href={TEMPLATE_URL} download className="mt-4 inline-flex min-h-10 items-center justify-center gap-2 rounded-xl border border-line-strong bg-surface px-4 text-sm font-semibold shadow-card transition hover:bg-surface-2"><Download className="size-4" /> Download the template (.xlsx)</a>
        </Card>
        <Card className="p-5 sm:p-6">
          <p className="flex items-center gap-2.5 font-semibold"><span className="grid size-7 place-items-center rounded-full bg-brand-600 text-sm font-bold text-white">2</span> Upload it</p>
          <p className="mt-1 text-sm text-muted">Excel (.xlsx) or CSV, up to 1000 students. Nothing is saved until you press <strong>Add</strong> after the check.</p>
          <input ref={input} type="file" accept=".xlsx,.csv,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet,text/csv" className="hidden" onChange={(e) => { pick(e.target.files?.[0] ?? null); e.target.value = '' }} />
          <Button className="mt-4" icon={Upload} loading={busy && !check && !done} onClick={() => input.current?.click()}>{file ? 'Choose another file' : 'Choose a file'}</Button>
          {file && <p className="mt-2 flex items-center gap-1.5 text-sm text-muted"><FileSpreadsheet className="size-4" /> {file.name}</p>}
        </Card>
      </div>

      {error && <div className="mt-4"><Alert tone="error">{error}</Alert></div>}

      {shown && (
        <div className="mt-6 space-y-4">
          {done ? (
            <Alert tone="success"><strong>Done.</strong> {done.summary.new_students} new student{done.summary.new_students === 1 ? '' : 's'} added{done.summary.existing_students ? `, ${done.summary.existing_students} already had accounts` : ''}{done.summary.new_parents ? `, ${done.summary.new_parents} parent account${done.summary.new_parents === 1 ? '' : 's'} made` : ''}. Download the logins now: passwords are shown only this once.</Alert>
          ) : (
            <Alert tone={problems.length ? 'warning' : 'info'}>Checked {check!.summary.rows} row{check!.summary.rows === 1 ? '' : 's'}. {problems.length ? `${problems.length} need fixing and will be skipped; ` : ''}nothing has been saved yet.</Alert>
          )}
          <div className="grid grid-cols-2 gap-3 sm:gap-4 lg:grid-cols-4">
            <StatTile icon={Users} label="New students" value={shown.summary.new_students} />
            <StatTile icon={CheckCircle2} tone="aqua" label="Already in Predictara" value={shown.summary.existing_students} sub="Reused, no duplicates" />
            <StatTile icon={Users} tone="violet" label="New parent accounts" value={shown.summary.new_parents} />
            <StatTile icon={AlertTriangle} tone="orange" label="Rows to fix" value={shown.summary.problems} />
          </div>
          {shown.summary.new_classes.length > 0 && <p className="text-sm">New classes: {shown.summary.new_classes.map((c) => <Pill key={c} className="mr-1">{c}</Pill>)}</p>}

          <div className="flex flex-wrap gap-2">
            {check && <Button icon={CheckCircle2} loading={busy} disabled={!good.length} onClick={save}>Add {good.length} student{good.length === 1 ? '' : 's'}</Button>}
            {done && <Button icon={Download} onClick={() => downloadLogins(done.rows)}>Download logins (Excel)</Button>}
          </div>

          {problems.length > 0 && (
            <Card>
              <CardHeader icon={AlertTriangle} title={`Rows to fix (${problems.length})`} subtitle="Fix these in the sheet and upload it again. Rows already added are not added twice." />
              <ul className="divide-y divide-line p-2 text-sm">
                {problems.map((r) => <li key={r.row} className="px-3 py-2"><span className="font-medium">Row {r.row}{r.student_name ? `: ${r.student_name}` : ''}</span> <span className="text-[var(--status-critical)]">{r.errors.join('; ')}</span></li>)}
              </ul>
            </Card>
          )}

          <Card>
            <CardHeader icon={Users} title={done ? 'Added' : 'Ready to add'} subtitle={done ? 'Give each student their login and password, and each parent the family code (or their login if a parent email was given).' : 'What will happen for each row.'} />
            <div className="mt-3 overflow-x-auto">
              <table className="w-full min-w-[44rem] text-sm">
                <thead className="bg-surface-2 text-left text-xs uppercase tracking-wide text-muted">
                  <tr className="border-b border-line">
                    <th className="px-5 py-2 font-medium">Row</th><th className="px-3 py-2 font-medium">Student</th><th className="px-3 py-2 font-medium">Grade</th><th className="px-3 py-2 font-medium">Class</th>
                    {done ? <><th className="px-3 py-2 font-medium">Login</th><th className="px-3 py-2 font-medium">Password</th><th className="px-3 py-2 font-medium">Family code</th><th className="px-3 py-2 font-medium">Parent</th></> : <><th className="px-3 py-2 font-medium">Student</th><th className="px-3 py-2 font-medium">Parent</th><th className="px-3 py-2 font-medium">Notes</th></>}
                  </tr>
                </thead>
                <tbody>
                  {good.slice(0, 300).map((r) => (
                    <tr key={r.row} className="border-b border-line last:border-0">
                      <td className="px-5 py-2 text-muted">{r.row}</td>
                      <td className="px-3 py-2 font-medium">{r.student_name}</td>
                      <td className="px-3 py-2">{r.grade}{r.section ? `-${r.section}` : ''}</td>
                      <td className="px-3 py-2">{r.class_name ?? '—'}</td>
                      {done ? (
                        <>
                          <td className="px-3 py-2 font-mono text-xs">{r.login}</td>
                          <td className="px-3 py-2 font-mono text-xs">{r.password ?? <span className="text-muted">already had one</span>}</td>
                          <td className="px-3 py-2 font-mono text-xs">{r.family_code}</td>
                          <td className="px-3 py-2 text-xs">{r.parent_login ? <>{r.parent_login}{r.parent_password && <span className="ml-1 font-mono">/ {r.parent_password}</span>}</> : '—'}</td>
                        </>
                      ) : (
                        <>
                          <td className="px-3 py-2"><Pill tone={r.student_status === 'new' ? 'brand' : 'neutral'}>{r.student_status === 'new' ? 'New account' : 'Already here'}</Pill></td>
                          <td className="px-3 py-2">{r.parent_email ? <Pill>{r.parent_status === 'new' ? 'New parent account' : 'Link existing parent'}</Pill> : <span className="text-xs text-muted">Family code</span>}</td>
                          <td className="px-3 py-2 text-xs text-muted">{r.notes.join('; ')}</td>
                        </>
                      )}
                    </tr>
                  ))}
                </tbody>
              </table>
              {good.length > 300 && <p className="px-5 py-3 text-sm text-muted">…and {good.length - 300} more{done ? ' (all are in the download)' : ''}.</p>}
            </div>
          </Card>
        </div>
      )}
    </div>
  )
}
