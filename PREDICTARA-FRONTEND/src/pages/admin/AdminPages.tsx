import { AlertTriangle, Bot, ClipboardCheck, FileText, KeyRound, Link2, Plus, School, Trash2, Users, Zap } from 'lucide-react'
import { Link } from 'react-router-dom'
import { useState, type FormEvent } from 'react'
import { Alert, Avatar, Button, Card, CardHeader, ErrorState, Input, Modal, ModalActions, PageHeader, Pill, ProgressBar, Segmented, Select, Spinner, StatTile, StatusBadge } from '../../components/ui'
import { ApiError, del, get, patch, post } from '../../lib/api'
import { useAuth } from '../../lib/auth'
import { CLASS_LEVELS } from '../../lib/classes'
import { dateShort } from '../../lib/format'
import { useApi } from '../../lib/hooks'
import type { Role, UserSummary } from '../../lib/types'

interface Overview {
  school: { name: string; code: string } | null
  users_by_role: Record<Role, number>
  reports_total: number
  reports_this_week: number
  pending_reviews: number
  overdue_reviews: number
  sla_days: number
  ai: { api_key_configured: boolean; model: string; successful_calls: number; fallbacks_served: number; remaining_calls_today: number; cooldown_active: boolean; last_error: string | null }
}

interface Usage {
  by_feature: Record<string, { api_calls: number; cache_hits: number; cache_hit_rate: number | null; output_tokens: number; avg_latency_ms: number }>
  assessments: number
  measured_calls_per_assessment: number | null
  calls_last_24h: number
  daily_limit: number
  estimated_assessments_left_today: number
}

export function AdminHome() {
  const ov = useApi<Overview>('/analytics/overview')
  const mod = useApi<{ moderator_enabled: boolean; sla_days: number }>('/moderator/settings')
  const [modError, setModError] = useState<string | null>(null)

  if (ov.loading && !ov.data) return <Spinner />
  if (ov.error) return <ErrorState error={ov.error} onRetry={ov.reload} />
  const o = ov.data!

  async function saveModeration(enabled: boolean, sla: number) {
    setModError(null)
    try {
      await post('/moderator/settings', { moderator_enabled: enabled, sla_days: sla })
    } catch (e) {
      setModError(e instanceof ApiError ? e.message : 'Could not save the setting')
    }
    mod.reload()
    ov.reload()
  }

  return (
    <div className="space-y-6">
      <PageHeader eyebrow="Admin" title={o.school?.name ?? 'School overview'} subtitle={o.school ? <>Students can join with school code <code className="rounded bg-surface-3 px-1.5 py-0.5 text-sm">{o.school.code}</code></> : undefined} />
      <div className="grid grid-cols-2 gap-3 sm:gap-4 lg:grid-cols-4">
        <StatTile icon={Users} label="Students" value={o.users_by_role.STUDENT} sub={`${o.users_by_role.TEACHER} teachers · ${o.users_by_role.PARENT} parents`} />
        <StatTile icon={FileText} tone="violet" label="Diagnostics" value={o.reports_total} sub={`${o.reports_this_week} this week`} />
        <StatTile icon={ClipboardCheck} tone="aqua" label="Awaiting review" value={o.pending_reviews} />
        <StatTile icon={AlertTriangle} tone="orange" label="Past review SLA" value={o.overdue_reviews} sub={`Target: ${o.sla_days} days`} />
      </div>

      <div className="grid grid-cols-1 gap-6">
        <Card>
          <CardHeader icon={ClipboardCheck} title="Teacher review" subtitle="Reports wait for a teacher before students and parents see them" />
          {mod.data && (
            <div className="space-y-4 p-5 pt-4">
              <label className="flex min-h-11 cursor-pointer items-center justify-between gap-4 rounded-xl bg-surface-2 px-4 ring-1 ring-inset ring-line">
                <span className="text-sm font-medium">Require teacher approval</span>
                <input type="checkbox" className="size-5 accent-brand-600" checked={mod.data.moderator_enabled} onChange={(e) => saveModeration(e.target.checked, mod.data!.sla_days)} />
              </label>
              {modError && <Alert tone="error">{modError}</Alert>}
              <Select label="Review target (SLA)" value={mod.data.sla_days} onChange={(e) => saveModeration(mod.data!.moderator_enabled, Number(e.target.value))}>
                {Array.from(new Set([1, 2, 3, 5, 7, mod.data.sla_days])).sort((a, b) => a - b).map((d) => <option key={d} value={d}>{d} day{d > 1 ? 's' : ''}</option>)}
              </Select>
            </div>
          )}
        </Card>
      </div>
    </div>
  )
}

export function UsersPage() {
  const { user: me } = useAuth()
  const users = useApi<UserSummary[]>('/auth/users')
  const links = useApi<{ id: string; parent_id: string; student_id: string }[]>('/auth/parent-links')
  const [creating, setCreating] = useState(false)
  const [resetFor, setResetFor] = useState<UserSummary | null>(null)
  const [linking, setLinking] = useState(false)
  const [roleFilter, setRoleFilter] = useState<'ALL' | Role>('ALL')
  const [error, setError] = useState<string | null>(null)

  if (users.loading && !users.data) return <Spinner />
  if (users.error) return <ErrorState error={users.error} onRetry={users.reload} />
  const all = users.data!
  const byId = new Map(all.map((u) => [u.id, u]))
  const shown = all.filter((u) => roleFilter === 'ALL' || u.role === roleFilter)

  async function act(fn: () => Promise<unknown>) {
    setError(null)
    try { await fn(); users.reload(); links.reload() } catch (e) { setError(e instanceof ApiError ? e.message : 'Action failed') }
  }

  return (
    <div className="space-y-6">
      <PageHeader eyebrow="Admin" title="Users" subtitle={<>Create accounts here. <Link className="font-semibold underline" to="/teacher/classes">Assign subject teachers and students in Classes</Link>.</>} action={<Button icon={Plus} onClick={() => setCreating(true)}>Add user</Button>} />
      {error && <Alert tone="error">{error}</Alert>}

      <Card>
        <div className="p-3">
          <Segmented label="Show" value={roleFilter} onChange={setRoleFilter} options={(['ALL', 'STUDENT', 'TEACHER', 'PARENT', 'ADMIN'] as const).map((r) => ({
            value: r,
            label: r === 'ALL' ? 'All' : `${r.charAt(0)}${r.slice(1).toLowerCase()}s`,
            count: r === 'ALL' ? all.length : all.filter((u) => u.role === r).length,
          }))} />
        </div>
        <div className="overflow-x-auto">
          <table className="w-full min-w-[40rem] text-sm">
            <thead><tr className="border-y border-line bg-surface-2 text-left text-xs text-muted"><th className="px-5 py-2 font-medium">Name</th><th className="px-5 py-2 font-medium">Role</th><th className="px-5 py-2 font-medium">Grade or subject</th><th className="px-5 py-2 font-medium">Joined</th><th /></tr></thead>
            <tbody>
              {shown.map((u) => (
                <tr key={u.id} className="border-b border-line">
                  <td className="px-5 py-3"><div className="flex items-center gap-3"><Avatar name={u.full_name} size="sm" /><div className="min-w-0"><p className="font-semibold">{u.full_name}</p><p className="truncate text-xs text-muted">{u.email}</p></div></div></td>
                  <td className="px-5 py-3">
                    <select aria-label={`Role for ${u.full_name}`} disabled={u.role === 'ADMIN'} value={u.role} onChange={(e) => {
                      const role = e.target.value
                      if (u.role !== 'ADMIN' && !confirm('Changing this role removes the current class assignments or family links for ' + u.full_name + '. Continue?')) return
                      act(() => patch(`/auth/user/${u.id}/role`, { role }))
                    }} className="min-h-9 rounded-lg border border-line-strong bg-surface px-2 py-1 text-sm capitalize">
                      {u.role === 'ADMIN' && <option value="ADMIN">School admin</option>}
                      {['STUDENT', 'TEACHER', 'PARENT'].map((r) => <option key={r} value={r}>{r.toLowerCase()}</option>)}
                    </select>
                  </td>
                  <td className="px-5 py-3 tabular">{u.role === 'STUDENT' ? u.grade_level : u.role === 'TEACHER' ? u.teaching_subjects?.join(', ') || 'Unassigned' : '—'}</td>
                  <td className="px-5 py-3 text-muted">{dateShort(u.created_at)}</td>
                  <td className="px-5 py-3 text-right">
                    <div className="flex justify-end gap-1">
                      <Button disabled={u.role === 'ADMIN'} size="sm" variant="ghost" icon={KeyRound} onClick={() => setResetFor(u)} aria-label={`Reset password for ${u.full_name}`} />
                      {u.id !== me!.id && u.role !== 'ADMIN' && <Button size="sm" variant="ghost" icon={Trash2} aria-label={`Delete ${u.full_name}`} onClick={() => { if (confirm(`Delete ${u.full_name}? This removes their assessments too.`)) act(() => del(`/auth/user/${u.id}`)) }} />}
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Card>

      <Card>
        <CardHeader icon={Link2} title="Parent ↔ student links" subtitle="Parents only see reports of linked students" action={<Button size="sm" variant="secondary" icon={Plus} onClick={() => setLinking(true)}>Link</Button>} />
        <ul className="space-y-2 p-5 pt-4">
          {(links.data ?? []).length === 0 && <p className="text-sm text-muted">No links yet.</p>}
          {(links.data ?? []).map((l) => (
            <li key={l.id} className="flex items-center justify-between gap-3 rounded-xl border border-line py-1.5 pl-4 pr-1.5 text-sm">
              <span className="min-w-0">{byId.get(l.parent_id)?.full_name ?? l.parent_id} <span className="text-muted">→</span> {byId.get(l.student_id)?.full_name ?? l.student_id}</span>
              <Button size="sm" variant="ghost" icon={Trash2} aria-label="Remove link" onClick={() => act(() => del(`/auth/parent-links/${l.id}`))} />
            </li>
          ))}
        </ul>
      </Card>

      <CreateUserModal open={creating} onClose={() => setCreating(false)} onDone={() => { setCreating(false); users.reload() }} />
      <ResetModal key={resetFor?.id ?? 'closed'} target={resetFor} onClose={() => setResetFor(null)} />
      <LinkModal open={linking} users={all} onClose={() => setLinking(false)} onDone={() => { setLinking(false); links.reload() }} />
    </div>
  )
}

function CreateUserModal({ open, onClose, onDone }: { open: boolean; onClose: () => void; onDone: () => void }) {
  const [f, setF] = useState({ full_name: '', email: '', password: '', role: 'TEACHER', grade_level: 6 })
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  async function submit(e: FormEvent) {
    e.preventDefault()
    setBusy(true)
    setError(null)
    try { await post('/auth/user/create', f); setF({ full_name: '', email: '', password: '', role: 'TEACHER', grade_level: 6 }); onDone() }
    catch (err) { setError(err instanceof ApiError ? err.message : 'Failed') } finally { setBusy(false) }
  }
  return (
    <Modal open={open} onClose={onClose} title="Add a user">
      <form onSubmit={submit} className="space-y-3">
        <Input label="Full name" required value={f.full_name} onChange={(e) => setF({ ...f, full_name: e.target.value })} />
        <Input label="Email" type="email" required value={f.email} onChange={(e) => setF({ ...f, email: e.target.value })} />
        <Input label="Temporary password" type="text" minLength={8} required value={f.password} onChange={(e) => setF({ ...f, password: e.target.value })} hint="Share it privately. They can change it from the key icon next to their name in the menu." />
        <div className="grid grid-cols-2 gap-3">
          <Select label="Role" value={f.role} onChange={(e) => setF({ ...f, role: e.target.value })}>{['STUDENT', 'TEACHER', 'PARENT'].map((r) => <option key={r} value={r}>{r.toLowerCase()}</option>)}</Select>
          <Select label="Grade" value={f.grade_level} onChange={(e) => setF({ ...f, grade_level: Number(e.target.value) })}>{CLASS_LEVELS.map((g) => <option key={g} value={g}>{g}</option>)}</Select>
        </div>
        {error && <Alert tone="error">{error}</Alert>}
        <ModalActions className="mt-2"><Button type="button" variant="secondary" onClick={onClose}>Cancel</Button><Button type="submit" loading={busy}>Create</Button></ModalActions>
      </form>
    </Modal>
  )
}

function ResetModal({ target, onClose }: { target: UserSummary | null; onClose: () => void }) {
  const [pw, setPw] = useState('')
  const [msg, setMsg] = useState<{ tone: 'success' | 'error'; text: string } | null>(null)
  if (!target) return null
  async function submit(e: FormEvent) {
    e.preventDefault()
    try { await post(`/auth/user/${target!.id}/reset-password`, { new_password: pw }); setMsg({ tone: 'success', text: 'Password updated.' }); setPw('') }
    catch (err) { setMsg({ tone: 'error', text: err instanceof ApiError ? err.message : 'Failed' }) }
  }
  return (
    <Modal open onClose={() => { setMsg(null); onClose() }} title={`Reset password · ${target.full_name}`}>
      <form onSubmit={submit} className="space-y-3">
        <Input label="New password" minLength={8} required value={pw} onChange={(e) => setPw(e.target.value)} hint="At least 8 characters. This signs them out everywhere." />
        {msg && <Alert tone={msg.tone}>{msg.text}</Alert>}
        <div className="flex justify-end"><Button type="submit">Set password</Button></div>
      </form>
    </Modal>
  )
}

function LinkModal({ open, users, onClose, onDone }: { open: boolean; users: UserSummary[]; onClose: () => void; onDone: () => void }) {
  const parents = users.filter((u) => u.role === 'PARENT')
  const students = users.filter((u) => u.role === 'STUDENT')
  const [p, setP] = useState('')
  const [s, setS] = useState('')
  const [error, setError] = useState<string | null>(null)
  async function submit() {
    setError(null)
    try { await post('/auth/parent-links', { parent_id: p || parents[0]?.id, student_id: s || students[0]?.id }); onDone() }
    catch (e) { setError(e instanceof ApiError ? e.message : 'Failed') }
  }
  return (
    <Modal open={open} onClose={onClose} title="Link a parent to a student">
      <div className="space-y-3">
        <Select label="Parent" value={p} onChange={(e) => setP(e.target.value)}>{parents.map((u) => <option key={u.id} value={u.id}>{u.full_name}</option>)}</Select>
        <Select label="Student" value={s} onChange={(e) => setS(e.target.value)}>{students.map((u) => <option key={u.id} value={u.id}>{u.full_name}</option>)}</Select>
        {error && <Alert tone="error">{error}</Alert>}
        {(!parents.length || !students.length) && <Pill><School className="mr-1 size-3" /> Create at least one parent and one student first.</Pill>}
      </div>
      <ModalActions className="mt-5"><Button variant="secondary" onClick={onClose}>Cancel</Button><Button onClick={submit} disabled={!parents.length || !students.length}>Link</Button></ModalActions>
    </Modal>
  )
}

export function PlatformUsage() {
  const stats = useApi<Overview['ai']>('/platform/ai')
  const usage = useApi<Usage>('/ai/usage')
  const [test, setTest] = useState<{ success: boolean; latency_ms?: number; message?: string; error?: string } | null>(null)
  const [testing, setTesting] = useState(false)
  async function runTest() {
    setTesting(true)
    try { setTest(await get('/ai/test')); usage.reload() } catch (e) { setTest({ success: false, error: e instanceof ApiError ? e.message : 'Failed' }) } finally { setTesting(false) }
  }
  if (stats.error) return <ErrorState error={stats.error} onRetry={stats.reload} />
  if (!stats.data) return <Spinner />
  const o = {ai: stats.data}
  return (
        <Card>
          <CardHeader icon={Bot} title="AI engine" subtitle={`Model: ${o.ai.model}`} action={<Button size="sm" variant="secondary" icon={Zap} loading={testing} onClick={runTest}>Test connection</Button>} />
          <div className="space-y-3 p-5 pt-4 text-sm">
            <div className="flex flex-wrap gap-2">
              <StatusBadge status={o.ai.api_key_configured ? 'good' : 'warning'} label={o.ai.api_key_configured ? 'API key configured' : 'No API key — using templates'} />
              {o.ai.cooldown_active && <StatusBadge status="serious" label="Paused after errors" />}
            </div>
            <div className="grid grid-cols-3 gap-2 sm:gap-3">
              <div className="rounded-xl bg-surface-2 p-3 ring-1 ring-inset ring-line"><p className="text-xl font-bold tabular">{o.ai.successful_calls}</p><p className="text-xs text-muted">AI reports</p></div>
              <div className="rounded-xl bg-surface-2 p-3 ring-1 ring-inset ring-line"><p className="text-xl font-bold tabular">{o.ai.fallbacks_served}</p><p className="text-xs text-muted">template fallbacks</p></div>
              <div className="rounded-xl bg-surface-2 p-3 ring-1 ring-inset ring-line"><p className="text-xl font-bold tabular">{o.ai.remaining_calls_today}</p><p className="text-xs text-muted">calls left today</p></div>
            </div>
            {usage.data && (
              <div className="rounded-xl border border-line p-3">
                <div className="mb-2 flex flex-wrap items-center justify-between gap-x-2 gap-y-1">
                  <p className="font-medium">Last 24 hours</p>
                  <span className="text-xs text-muted">{usage.data.calls_last_24h}/{usage.data.daily_limit} calls · ≈{usage.data.estimated_assessments_left_today} more assessments today</span>
                </div>
                <ProgressBar value={usage.data.calls_last_24h / Math.max(usage.data.daily_limit, 1)} label="Daily quota used" />
                <div className="overflow-x-auto"><table className="mt-3 w-full min-w-[22rem] text-xs">
                  <thead><tr className="text-left text-muted"><th className="py-1 font-medium">Feature</th><th className="font-medium">API calls</th><th className="font-medium">From cache</th><th className="font-medium">Avg time</th></tr></thead>
                  <tbody className="tabular">
                    {Object.entries(usage.data.by_feature).map(([f, d]) => (
                      <tr key={f} className="border-t border-line"><td className="py-1 capitalize">{f}</td><td>{d.api_calls}</td><td>{d.cache_hits}{d.cache_hit_rate !== null ? ` (${Math.round(d.cache_hit_rate * 100)}%)` : ''}</td><td>{(d.avg_latency_ms / 1000).toFixed(1)}s</td></tr>
                    ))}
                    {Object.keys(usage.data.by_feature).length === 0 && <tr><td colSpan={4} className="py-2 text-muted">No AI calls yet.</td></tr>}
                  </tbody>
                </table></div>
                {usage.data.measured_calls_per_assessment !== null && <p className="mt-2 text-xs text-muted">Measured: {usage.data.measured_calls_per_assessment} API calls per assessment</p>}
              </div>
            )}
            {o.ai.last_error && <p className="text-xs text-muted">Last error: {o.ai.last_error}</p>}
            {test && <Alert tone={test.success ? 'success' : 'error'}>{test.success ? `Connected in ${test.latency_ms} ms.` : test.error ?? test.message}</Alert>}
          </div>
        </Card>

  )
}
