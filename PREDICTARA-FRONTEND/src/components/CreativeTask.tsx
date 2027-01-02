import { useState, type FormEvent } from 'react'
import { Link } from 'react-router-dom'
import { PencilLine } from 'lucide-react'
import { post } from '../lib/api'
import { useApi } from '../lib/hooks'
import type { Report } from '../lib/types'
import { Alert, Button, Card, CardHeader, Select, Textarea } from './ui'
import { useT } from '../lib/i18n'

export function WrittenQueue({teacher = false}: {teacher?: boolean}) {
  const {t} = useT()
  const {data} = useApi<{id: string; subject: string; student: string; section?: string}[]>('/create-tasks')
  if (!data?.length) return null
  return <Card className="mb-5 p-4">
    <h2 className="font-bold">{teacher ? 'Written work to review' : t('Your written tasks')}</h2>
    {data.map(row => <Link className="block py-2 text-sm font-semibold text-brand-700 underline dark:text-brand-300" key={row.id} to={'/report/' + row.id + '#' + (row.section || 'create')}>
      {teacher && row.student + ' · '}{row.subject} · {teacher ? row.section === 'reasoning' ? 'Review written steps' : 'Mark response' : t('Open task')}
    </Link>)}
  </Card>
}

export function CreativeTask({report, teacher, student, refresh}: {report: Report; teacher: boolean; student: boolean; refresh: () => void}) {
  const {t} = useT()
  const [busy,setBusy] = useState(false)
  const [error,setError] = useState('')
  const task = report.creative_task
  const action = teacher && !task ? 'assign' : teacher && task?.answer && task.score == null ? 'review' :
    student && task && !task.answer ? 'submit' : null
  if (!task && !action) return null
  async function send(e: FormEvent<HTMLFormElement>) {
    e.preventDefault()
    const values = new FormData(e.currentTarget)
    setBusy(true); setError('')
    try {
      await post('/report/' + report.id + '/create-task/' + action, {
        text: values.get('text'), score: action === 'review' ? Number(values.get('score')) : undefined,
      })
      refresh()
    } catch (e) { setError(e instanceof Error ? e.message : 'Please try again.') } finally { setBusy(false) }
  }
  return <section id="create" className="scroll-mt-24">
    <Card>
      <CardHeader icon={PencilLine} title={t('Create · Written task')} subtitle={report.cognitive_profile?.comprehensive ? t('A teacher scores the design and explanation out of 3.') : t('A teacher marks this separately from the test score.')} />
      <div className="space-y-4 p-5 pt-2 text-sm">
        {task && <p className="whitespace-pre-wrap break-words font-semibold">{task.prompt}</p>}
        {task?.answer && <div className="whitespace-pre-wrap break-words rounded-xl bg-surface-2 p-4">{task.answer}</div>}
        {task?.score != null ? <Alert tone="success"><b>{task.score}/3</b> · {task.feedback}</Alert> :
          task?.answer && !teacher ? <p>{t('Submitted for teacher review')}</p> :
          task && !student && !task.answer ? <p>{t('Waiting for the student')}</p> : null}
        {action && <form key={action} onSubmit={send} className="no-print space-y-3">
          {action === 'review' && <Select name="score" label="Create rubric" required defaultValue="">
            <option value="" disabled>Choose a score</option>
            <option value="0">0 · No relevant response</option>
            <option value="1">1 · Relevant idea, incomplete solution</option>
            <option value="2">2 · Valid design with partial explanation</option>
            <option value="3">3 · Original solution that meets the brief and explains why</option>
          </Select>}
          <Textarea required minLength={3} maxLength={3000} name="text" rows={4}
            label={action === 'assign' ? 'Ask the student to design something and explain their reasoning' : action === 'review' ? 'Feedback' : t('Your written answer')} />
          {error && <Alert tone="error">{error}</Alert>}
          <Button type="submit" loading={busy}>{action === 'assign' ? 'Assign written task' : action === 'review' ? 'Save score and feedback' : t('Submit written answer')}</Button>
        </form>}
      </div>
    </Card>
  </section>
}
