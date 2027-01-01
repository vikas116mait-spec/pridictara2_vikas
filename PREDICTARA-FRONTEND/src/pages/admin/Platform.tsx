import { useState, type FormEvent } from 'react'
import { Link } from 'react-router-dom'
import { Building2, Users, GraduationCap, FileText, Plus, ChartColumn, KeyRound, UserPlus, Pencil } from 'lucide-react'
import { Alert, Button, Card, CardHeader, ErrorState, Input, Modal, ModalActions, PageHeader, Pill, Select, Spinner, StatTile } from '../../components/ui'
import { patch, post } from '../../lib/api'
import { PlatformUsage } from './AdminPages'
import { useApi } from '../../lib/hooks'
import { useT } from '../../lib/i18n'

type Admin = {id: string; name: string; email: string; active: boolean}
type School = {id: string; name: string; code: string; active: boolean; teachers: number; students: number; admins: Admin[];
  reports: number; classes: number; answers: number; right: number; bloom: Record<string, {total: number; right: number}>}
type Directory = {id: string; name: string; role: string; grade: number}
type Event = {id: string; action: string; actor: string; school: string | null; target: string; at: string}
type Dialog = {kind: 'New school' | 'Rename school' | 'Appoint admin' | 'Reset password'; school?: School; admin?: Admin}
const percent = (right: number, total: number) => total ? Math.round(right / total * 100) + '%' : '—'
const message = (e: unknown) => e instanceof Error ? e.message : 'Please try again.'

export function OwnerSetup() {
  const { t } = useT()
  const [error, setError] = useState('')
  const [email, setEmail] = useState('')
  const [busy, setBusy] = useState(false)
  async function activate(e: FormEvent<HTMLFormElement>) {
    e.preventDefault()
    const data = new FormData(e.currentTarget)
    setError('')
    if (data.get('new_password') !== data.get('repeat')) return setError(t('Passwords must match.'))
    setBusy(true)
    try {
      const result = await post<{email: string}>('/auth/setup-owner', {setup_code: String(data.get('code')).trim(), new_password: data.get('new_password')})
      setEmail(result.email)
    } catch (e) { setError(t(message(e))) } finally { setBusy(false) }
  }
  return <main className="mx-auto max-w-md px-4 py-16"><Card className="space-y-5 p-6">
    <PageHeader eyebrow="Predictara" title={t('Super Admin setup')} />
    {email ? <Alert tone="success">{t('Your account is ready. Sign in with {email}.', { email })}</Alert> :
      <form className="space-y-4" onSubmit={activate}>
        <p className="text-sm text-muted">{t('In Render, open the backend service and select Environment. Copy the one-time code stored under')} <code className="break-all font-semibold">SUPER_ADMIN_SETUP_CODE</code>.</p>
        <Input label={t('Setup code')} name="code" required minLength={32} maxLength={256} type="password" autoComplete="off" />
        <Input label={t('New password (12+ characters)')} name="new_password" minLength={12} maxLength={72} type="password" required autoComplete="new-password" />
        <Input label={t('Repeat password')} name="repeat" type="password" required autoComplete="new-password" />
        {error && <Alert tone="error">{error}</Alert>}
        <Button loading={busy} type="submit">{t('Activate account')}</Button>
      </form>}
    <Link to="/super-admin/login" className="inline-flex min-h-11 items-center text-sm font-semibold text-brand-700 hover:underline dark:text-brand-300">{t('Super Admin login')}</Link>
  </Card></main>
}

function Compare({schools}: {schools: School[]}) {
  return <Card>
    <CardHeader icon={ChartColumn} title="Learning across schools" subtitle="Accuracy uses all scored answers. Skill columns use only confirmed tags or reviewed written tasks. A dash means no evidence." />
    <div className="overflow-x-auto px-5 pb-4">
      <table className="w-full text-left text-sm tabular">
        <thead><tr>{['School', 'Accuracy', 'Remember', 'Understand', 'Apply', 'Analyse', 'Evaluate', 'Create'].map(l => <th key={l} className="py-3 pr-5 font-medium text-muted">{l}</th>)}</tr></thead>
        <tbody>{schools.map(s => <tr key={s.id} className="border-t border-line">
          <th className="min-w-36 py-4 pr-3">{s.name}</th><td>{percent(s.right,s.answers)}</td>
          {['remember','understand','apply','analyse','evaluate','create'].map(k => {
            const v = s.bloom[k]
            return <td key={k}>{v ? <>{percent(v.right,v.total)}<p className="text-xs text-muted">{v.right}/{v.total}{k === 'create' && ' pts'}</p></> : '—'}</td>
          })}
        </tr>)}</tbody>
      </table>
    </div>
  </Card>
}

function Members({school}: {school: School}) {
  const {data, error, reload} = useApi<Directory[]>('/platform/schools/' + school.id + '/directory', true)
  const [search, setSearch] = useState('')
  if (error) return <ErrorState error={error} onRetry={reload} />
  return <div className="space-y-4">
    <Input label="Find a student, teacher or parent" type="search" value={search} onChange={e => setSearch(e.target.value)} />
    {!data ? <Spinner /> : <ul className="divide-y divide-line">{data.filter(m => m.name.toLowerCase().includes(search.toLowerCase())).map(m =>
      <li key={m.id} className="flex flex-wrap justify-between gap-2 py-3 text-sm"><span>{m.name} · {m.role.toLowerCase()}</span>
        {m.role === 'STUDENT' && <Link className="font-semibold text-brand-600 underline" to={'/students/' + m.id}>Grade {m.grade} · Reports</Link>}</li>)}
      {!data.length && <li>No accounts yet.</li>}</ul>}
  </div>
}

export function Activity() {
  const {data,error,reload} = useApi<Event[]>('/platform/events')
  if (error) return <ErrorState error={error} onRetry={reload} />
  if (!data) return <Spinner />
  return <div className="space-y-6">
    <PageHeader eyebrow="Super Admin" title="Activity log" subtitle="The latest 100 administrative actions and record views." />
    <Card className="divide-y divide-line px-5">
      {!data.length && <p className="py-6">No activity yet.</p>}
      {data.map(e => <div key={e.id} className="flex flex-wrap items-start justify-between gap-2 py-4 text-sm">
        <div className="min-w-0"><p className="font-semibold">{e.action} · {e.school || 'Platform'}</p>
          <p className="mt-1 break-all text-xs text-muted">{e.actor} · {e.target}</p></div>
        <time className="text-muted">{new Date(e.at).toLocaleString()}</time>
      </div>)}
    </Card>
    <PlatformUsage />
  </div>
}

export default function Platform() {
  const {data,error,reload} = useApi<{schools: School[]; unassigned_admins: Admin[]}>('/platform/schools')
  const [dialog, setDialog] = useState<Dialog | null>(null)
  const [directory, setDirectory] = useState<School | null>(null)
  const [busy,setBusy] = useState(false)
  const [filter,setFilter] = useState('')
  const [failure,setFailure] = useState('')
  const [notice,setNotice] = useState('')
  if (error) return <ErrorState error={error} onRetry={reload} />
  if (!data) return <Spinner />
  const schools = data.schools
  const sum = (key: 'students'|'teachers'|'reports') => schools.reduce((n,s) => n+s[key], 0)
  const results = schools.filter(s => [s.name,s.code,...s.admins.map(a=>a.email)].join(' ').toLowerCase().includes(filter.trim().toLowerCase()))
  const path = (s: School) => '/platform/schools/' + s.id
  const open = (d: Dialog) => { setFailure(''); setNotice(''); setDialog(d) }
  async function update(fn: () => Promise<unknown>, success: string) {
    if (busy) return
    setBusy(true); setFailure(''); setNotice('')
    try { await fn(); setDialog(null); setNotice(success); reload() }
    catch (e) { setFailure(message(e)) } finally { setBusy(false) }
  }
  function save(e: FormEvent<HTMLFormElement>) {
    e.preventDefault()
    if (!dialog) return
    const fields = Object.fromEntries(new FormData(e.currentTarget))
    const school = dialog.school
    if (!school) { setFilter(''); return update(() => post('/platform/schools', fields), 'School created. Appoint an admin to get started.') }
    if (dialog.admin) return update(() => post(path(school) + '/admins/' + dialog.admin!.id + '/reset',fields), 'Password reset. Previous sessions have ended.')
    if (dialog.kind === 'Rename school') return update(() => patch(path(school),fields), 'School name updated.')
    return update(() => post(path(school) + '/admins',fields), 'School administrator appointed.')
  }
  function toggle(s: School, a?: Admin) {
    const target = a || s
    const verb = target.active ? 'Suspend' : 'Reactivate'
    if (!window.confirm(verb + ' ' + target.name + '?' + (s.active && !a ? ' Everyone in this school will lose access. Their records will be retained.' : ''))) return
    return update(() => patch(path(s) + (a ? '/admins/' + a.id : ''), {active: !target.active}), 'Access updated for ' + target.name + '.')
  }
  return <div className="space-y-6">
    <PageHeader eyebrow="Super Admin" title="Schools" subtitle="Manage schools, appoint administrators and compare learning results."
      action={<Button icon={Plus} onClick={() => open({kind:'New school'})}>New school</Button>} />
    <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
      <StatTile icon={Building2} label="Schools" value={schools.length} sub={schools.filter(s => s.active).length + ' active'} />
      <StatTile icon={Users} label="Teachers" tone="violet" value={sum('teachers')} />
      <StatTile icon={GraduationCap} label="Students" tone="aqua" value={sum('students')} />
      <StatTile icon={FileText} label="Reports" tone="orange" value={sum('reports')} />
    </div>
    {failure && !dialog && <Alert tone="error">{failure}</Alert>}
    {notice && <Alert tone="success">{notice}</Alert>}
    {data.unassigned_admins.map(a => <Card key={a.id} className="p-5">
      <form className="flex flex-wrap items-end gap-3" onSubmit={e => {
        e.preventDefault()
        const sid = String(new FormData(e.currentTarget).get('sid'))
        if (confirm('Grant ' + a.email + ' administrator access to ' + schools.find(s => s.id === sid)?.name + '?'))
          update(() => post('/platform/schools/' + sid + '/assign/' + a.id), 'Administrator assigned.')
      }}>
        <Select required label={'Unassigned admin · ' + a.email} name="sid" defaultValue=""><option value="" disabled>Select school</option>
          {schools.map(s => <option key={s.id} value={s.id}>{s.name} · {s.code}</option>)}</Select>
        <Button type="submit" disabled={busy}>Assign school</Button>
      </form>
    </Card>)}
    <Input label="Search schools" type="search" placeholder="School name, code or admin email" value={filter} onChange={e => setFilter(e.target.value)} />
    {results.length ? <Compare schools={results} /> : <Alert>{filter ? 'No matching schools.' : 'Create your first school to get started.'}</Alert>}
    <div className="grid gap-5 xl:grid-cols-2">{results.map(s =>
      <Card key={s.id} className="min-w-0 space-y-4 p-5">
        <div className="flex flex-wrap items-start justify-between gap-2">
          <div className="min-w-0"><h2 className="break-words text-xl font-bold">{s.name}</h2><p className="mt-1 text-sm text-muted">Join code <code className="select-all">{s.code}</code></p></div>
          <Pill tone={s.active ? 'success' : 'warning'}>{s.active ? 'Active' : 'Suspended'}</Pill>
        </div>
        <p className="text-sm">{s.students} students · {s.teachers} teachers · {s.classes} classes · {s.reports} reports</p>
        <div className="rounded-2xl bg-surface-2 p-4">
          <h3 className="mb-2 text-sm font-bold">School administrators</h3>
          {!s.admins.length && <p className="text-sm text-muted">No administrator yet.</p>}
          {s.admins.map(a => <div key={a.id} className="border-t border-line py-2 text-sm">
            <p className="break-words font-medium">{a.name}{!a.active && ' · Suspended'}</p>
            <p className="break-all text-muted">{a.email}</p>
            <div className="mt-1 flex flex-wrap gap-1"><Button variant="ghost" size="sm" disabled={busy} onClick={() => toggle(s,a)}>{a.active ? 'Suspend admin' : 'Enable admin'}</Button>
              <Button variant="ghost" size="sm" icon={KeyRound} onClick={() => open({kind:'Reset password',school:s,admin:a})}>Reset password</Button></div>
          </div>)}
          <Button variant="secondary" className="mt-3" icon={UserPlus} size="sm" onClick={() => open({kind:'Appoint admin',school:s})}>Appoint admin</Button>
        </div>
        <div className="flex flex-wrap gap-2">
          <Button size="sm" onClick={() => setDirectory(s)}>Directory &amp; reports</Button>
          <Button size="sm" variant="secondary" icon={Pencil} onClick={() => open({kind:'Rename school',school:s})}>Rename</Button>
          <Button size="sm" variant="ghost" disabled={busy} onClick={() => toggle(s)}>{s.active ? 'Suspend school' : 'Activate school'}</Button>
        </div>
      </Card>)}</div>
    {directory && <Modal open title={directory.name} onClose={() => setDirectory(null)}><Members school={directory} /></Modal>}
    {dialog && <Modal open title={dialog.kind} onClose={() => { if (!busy) { setFailure(''); setDialog(null) } }}>
      <form className="space-y-4" onSubmit={save}>
        {dialog.school && <p className="text-sm text-muted">{dialog.school.name} · {dialog.admin?.email || dialog.school.code}</p>}
        {dialog.kind === 'New school' || dialog.kind === 'Rename school' ?
          <Input label="School name" name="name" minLength={2} maxLength={255} required defaultValue={dialog.school?.name} /> :
          <>{!dialog.admin && <><Input label="Admin name" name="full_name" required /><Input label="Email" name="email" type="email" required /></>}
            <Input label="New password (12+ characters)" type="password" autoComplete="new-password" required name={dialog.admin ? 'new_password' : 'password'} minLength={12} maxLength={72} />
          </>}
        {failure && <Alert tone="error">{failure}</Alert>}
        <ModalActions><Button variant="ghost" disabled={busy} onClick={() => setDialog(null)}>Cancel</Button><Button type="submit" loading={busy}>Save</Button></ModalActions>
      </form>
    </Modal>}
  </div>
}
