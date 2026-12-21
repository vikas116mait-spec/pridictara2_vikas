import { useApi } from '../lib/hooks'
import type { ClassInfo } from '../lib/types'
import { Select } from './ui'

/** "All students" or one class. Hidden until the school has a class, so nothing changes for schools without them. */
export function ClassPicker({ value, onChange, className = 'col-span-2 sm:w-48' }: { value: string; onChange: (id: string) => void; className?: string }) {
  const { data } = useApi<{ classes: ClassInfo[] }>('/classes')
  const classes = data?.classes ?? []
  if (classes.length === 0) return null
  return (
    <div className={className}>
      <Select label="Class" value={value} onChange={(e) => onChange(e.target.value)}>
        <option value="">All students</option>
        {classes.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
      </Select>
    </div>
  )
}
