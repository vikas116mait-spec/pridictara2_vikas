import { Link } from 'react-router-dom'
import { useAuth } from '../lib/auth'
import { useApi } from '../lib/hooks'
import type { ClassInfo } from '../lib/types'
import { Select } from './ui'

/** "All students" or one class. Always make the scope explicit. */
export function ClassPicker({ value, onChange, className = 'col-span-2 sm:w-48' }: { value: string; onChange: (id: string) => void; className?: string }) {
  const admin = useAuth().user?.role === 'ADMIN'
  const { data } = useApi<{ classes: ClassInfo[] }>('/classes')
  const classes = data?.classes ?? []
  if (data && classes.length === 0) return <p className="text-sm text-muted">{admin ? <Link to="/teacher/classes" className="underline">Create your first class</Link> : 'No assigned classes. Contact your admin.'}</p>
  return (
    <div className={className}>
      <Select label="Class" value={value} onChange={(e) => onChange(e.target.value)}>
        <option value="">{admin ? 'All school students' : 'All my classes'}</option>
        {classes.map((c) => <option key={c.id} value={c.id}>{c.name} · {c.subject}</option>)}
      </Select>
    </div>
  )
}
