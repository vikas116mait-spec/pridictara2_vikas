import { Link } from 'react-router-dom'
import { useApi } from '../lib/hooks'
import type { ClassInfo } from '../lib/types'
import { Select } from './ui'

/** "All students" or one class. Always make the scope explicit. */
export function ClassPicker({ value, onChange, className = 'col-span-2 sm:w-48' }: { value: string; onChange: (id: string) => void; className?: string }) {
  const { data } = useApi<{ classes: ClassInfo[] }>('/classes')
  const classes = data?.classes ?? []
  if (data && classes.length === 0) return <p className="text-sm text-muted">School-wide data · <Link to="/teacher/classes" className="underline">Create your first class</Link></p>
  return (
    <div className={className}>
      <Select label="Class" value={value} onChange={(e) => onChange(e.target.value)}>
        <option value="">School-wide · All students</option>
        {classes.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
      </Select>
    </div>
  )
}
