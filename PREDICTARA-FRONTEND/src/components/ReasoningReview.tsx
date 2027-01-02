import { useState, type FormEvent } from 'react'
import { ListChecks } from 'lucide-react'
import { post } from '../lib/api'
import { useT } from '../lib/i18n'
import type { Report } from '../lib/types'
import { Alert, Button, Card, CardHeader, Select, Textarea } from './ui'

export function ReasoningReview({report, teacher, refresh}: {report: Report; teacher: boolean; refresh: () => void}) {
  const {t} = useT()
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  if (!report.reasoning) return null
  const {answers, review} = report.reasoning
  const editable = teacher && !review
  const rows = Object.entries(answers)
  async function send(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (busy || !editable) return
    const data = new FormData(event.currentTarget)
    const ratings = rows.map(([id, response]) => [id, {
      scores: response.steps.map((step, index) => step ? Number(data.get(id + '-' + index)) : null),
      feedback: data.get(id + '-feedback'),
    }])
    setBusy(true)
    setError('')
    try {
      await post('/report/' + report.id + '/reasoning', {answers: Object.fromEntries(ratings)})
      refresh()
    } catch (e) { setError(e instanceof Error ? e.message : 'Please try again.') }
    finally { setBusy(false) }
  }
  return <section id="reasoning" className="scroll-mt-24">
    <Card>
      <CardHeader icon={ListChecks} title={t('Written reasoning')} subtitle={t('Feedback on these steps is separate from the test score.')} />
      <form onSubmit={send} className="space-y-4 p-5 pt-2 text-sm">
        {editable && <Alert>Score each attempted step for accuracy and explanation. Blank steps receive no mark. Check the reasoning even when the selected option is correct.</Alert>}
        {!teacher && !review && <p>{t('Submitted for teacher review')}</p>}
        {rows.map(([id, response]) => {
          const question = report.graded_items?.find(q => q.question_id === id)
          const mark = review?.[id]
          return <fieldset key={id} className="min-w-0 space-y-3 rounded-xl border border-line p-4">
            <legend className="px-1 font-bold">{t(response.skill[0].toUpperCase() + response.skill.slice(1))}</legend>
            <p className="break-words font-semibold">{question?.prompt}</p>
            {question?.selected_text && <p className="text-muted">{t('Selected answer')} · {question.selected_text}</p>}
            {response.steps.map((step, index) => <div key={index} className="space-y-2">
              <p className="text-muted">{t(response.prompts[index])}</p>
              <div className="whitespace-pre-wrap break-words rounded-lg bg-surface-2 p-3">
                {step || t('No response')}
                {mark?.scores[index] != null && <strong className="ml-2">{mark.scores[index]}/2</strong>}
              </div>
              {editable && step && <Select name={id + '-' + index} required defaultValue="" label={'Step ' + (index + 1)}>
                <option value="" disabled>Choose a score</option>
                <option value="0">0 · Incorrect or unrelated</option>
                <option value="1">1 · Partly correct or incomplete</option>
                <option value="2">2 · Correct and clearly explained</option>
              </Select>}
            </div>)}
            {editable && <Textarea label="Feedback and next step" required name={id + '-feedback'} minLength={3} maxLength={1000} rows={2} />}
            {mark && <p className="whitespace-pre-wrap break-words border-l-2 border-brand-500 pl-3">{mark.feedback}</p>}
          </fieldset>
        })}
        {error && <Alert tone="error">{error}</Alert>}
        {editable && <Button type="submit" loading={busy}>Save step feedback</Button>}
      </form>
    </Card>
  </section>
}
