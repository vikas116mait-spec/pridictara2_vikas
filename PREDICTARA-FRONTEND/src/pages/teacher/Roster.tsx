import { useSubjectOptions } from '../../lib/useSubjectOptions'
import { useState } from 'react'
import { Link } from 'react-router-dom'
import { Card, ErrorState, Input, Select, Spinner } from '../../components/ui'
import { useAuth } from '../../lib/auth'
import { useApi } from '../../lib/hooks'

type Row = {
  id: string; full_name: string; grade_level?: number; section?: string
  classes: { id: string; name: string; subject: string; teacher_name: string | null; mine: boolean }[]
}

export default function Roster() {
  const admin = useAuth().user?.role === 'ADMIN'
  const { subjects, offered } = useSubjectOptions(admin)
  const [search, setSearch] = useState('')
  const [filter, setFilter] = useState('all')
  const { data, error, reload } = useApi<{ students: Row[] }>('/teacher/roster')
  if (error) return <ErrorState error={error} onRetry={reload} />
  if (!data) return <Spinner />
  const visible = data.students.filter(s => {
    if (subjects.includes(filter) && (!offered(s.grade_level, filter)
      || s.classes.some(c => c.subject === filter && c.teacher_name))) return false
    if (filter === 'missing' && s.classes.some(c => c.teacher_name)) return false
    return [s.full_name, ...s.classes.flatMap(c => [c.name, c.teacher_name, c.subject])]
      .join(' ').toLowerCase().includes(search.trim().toLowerCase())
  })
  return <Card className="mt-6 p-5">
    <h2 className="text-lg font-semibold">{admin ? 'Student and teacher directory' : 'My students'}</h2>
    <p className="mt-1 text-sm text-muted">{admin ? 'Open a class to enrol students. Use the filters to find missing subject assignments.' : 'Only students enrolled in your classes appear here.'}</p>
    <div className="my-4 grid gap-3 sm:grid-cols-2">
      <Input label="Search by student, class, teacher or subject" value={search} onChange={e => setSearch(e.target.value)} />
      {admin && <Select label="Show" value={filter} onChange={e => setFilter(e.target.value)}>
        <option value="all">All students</option>{subjects.map(s =>
          <option key={s} value={s}>No {s === 'Mathematics' ? 'Maths' : s} teacher</option>)}<option value="missing">No teacher assigned</option>
      </Select>}
    </div>
    <div className="max-h-96 divide-y divide-line overflow-auto text-sm">
      {!visible.length && <p className="py-2 text-muted">No students match this filter.</p>}
      {visible.map(s => <div key={s.id} className="grid gap-2 py-3 sm:grid-cols-3">
        <div><Link className="font-semibold hover:underline" to={'/students/' + s.id}>{s.full_name}</Link>
          <p className="text-xs text-muted">{s.grade_level && 'Grade ' + s.grade_level} {s.section}</p></div>
        <div className="space-y-2 sm:col-span-2">{s.classes.length ? s.classes.map(c =>
          <Link key={c.id} to={'/teacher/classes/' + c.id} className="grid gap-1 hover:underline sm:grid-cols-2">
            <span>{c.name} · {c.subject}</span><span>{c.teacher_name ?? 'No teacher assigned'}{c.mine && ' (you)'}</span>
          </Link>) : <p className="text-muted">No class assigned</p>}</div>
      </div>)}
    </div>
  </Card>
}
