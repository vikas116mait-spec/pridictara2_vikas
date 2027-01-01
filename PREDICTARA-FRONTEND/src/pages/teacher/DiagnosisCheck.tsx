import { useState } from 'react'
import { Alert, Button, ErrorState, Modal, ModalActions, Select, Spinner } from '../../components/ui'
import { ApiError, post } from '../../lib/api'
import { useApi } from '../../lib/hooks'
import type { QueueItem } from '../../lib/types'

interface Answer {
  prompt?: string
  validation_issue?: string
  selected_text?: string
  correct_text?: string
  is_correct: boolean
  unsure: boolean
  hint_used: boolean
  time_spent_seconds: number
}
interface Topic { id: string; name: string; answers: Answer[] }
const choices = { gap: 'Likely gap', ok: 'No clear gap', unsure: 'Need more evidence' }
type Choice = keyof typeof choices
type Comparison = { id: string; name: string; teacher: Choice; model: Choice; agree: boolean | null }
type Result = { compared: number; matched: number; skipped: number; results: Comparison[] }

export function DiagnosisCheck({ item, close, refresh }: { item: QueueItem; close: () => void; refresh: () => void }) {
  const path = '/moderator/validation/' + item.id
  const evidence = useApi<{ topics: Topic[] }>(path)
  const [topics, setTopics] = useState<Record<string, Choice>>({})
  const [ratings, setRatings] = useState<Record<string, string>>({})
  const [result, setResult] = useState<Result>()
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState('')
  const ready = evidence.data?.topics.length && evidence.data.topics.every(t => topics[t.id])
  function finish() {
    if (saving) return
    close()
    if (result) refresh()
  }
  async function save() {
    if (!ready || saving) return
    setSaving(true)
    setError('')
    try {
      const mastery = Object.fromEntries(Object.entries(ratings)
        .filter(([id, rating]) => topics[id] === 'ok' && rating)
        .map(([id, rating]) => [id, rating === 'yes']))
      setResult(await post<Result>(path, { topics, mastery }))
    } catch (e) {
      setError(e instanceof ApiError ? e.message : 'Could not save. Try again.')
    } finally { setSaving(false) }
  }
  return <Modal open onClose={finish} title={'Check answers · ' + item.student_name}>
    {result ? <>
      <Alert>{result.compared ? result.matched + ' of ' + result.compared + ' judgements agree.' : 'No comparable judgements.'} {result.skipped} inconclusive. The report still needs release.</Alert>
      {result.results.map(r => <div key={r.id} className="border-b border-line py-3 text-sm">
        <p className="font-semibold">{r.name}{r.agree === false && ' · Review difference'}</p>
        <p>You chose {choices[r.teacher]} · Predictara chose {choices[r.model]}</p>
      </div>)}
    </> : evidence.error ? <ErrorState error={evidence.error} onRetry={evidence.reload} /> : !evidence.data ? <Spinner /> : <>
      <p className="text-sm text-muted">Judge each topic before opening the diagnosis. Choose a likely gap for repeated errors that suggest missing understanding. Use “Need more evidence” for uncertain cases. Your comparison is saved once and does not release the report.</p>
      {evidence.data.topics.map(t => <fieldset key={t.id} className="mt-5 min-w-0 space-y-2">
        <legend className="font-semibold">{t.name}</legend>
        {!t.answers.length && <p className="text-sm">No answer evidence available.</p>}
        {t.answers.map((a,i) => <div key={i} className="rounded-xl border border-line p-3 text-sm [overflow-wrap:anywhere]">
          <p>{a.prompt || 'Original question unavailable'}</p>
          <p className="mt-1 text-muted">{a.unsure ? 'Unsure' : a.is_correct ? 'Correct' : 'Incorrect'} · {a.selected_text || 'Choice unavailable'}{a.hint_used && ' · Hint used'}{a.time_spent_seconds > 0 && ' · ' + a.time_spent_seconds + 's'}</p>
          {a.validation_issue && <Alert tone="warning">{a.validation_issue}</Alert>}
          {a.correct_text && <p>Answer key · {a.correct_text}</p>}
        </div>)}
        <Select label={'Your judgement for ' + t.name} value={topics[t.id] || ''} onChange={e => setTopics({ ...topics, [t.id]: e.target.value as Choice })}>
          <option value="" disabled>Choose a judgement</option>
          {Object.entries(choices).map(([id,name]) => <option key={id} value={id}>{name}</option>)}
        </Select>
        {topics[t.id] === 'ok' && <Select label="Independent mastery (optional)" value={ratings[t.id] ?? ''} onChange={e => setRatings({ ...ratings, [t.id]: e.target.value })}>
          <option value="">Skip mastery rating</option>
          <option value="yes">Demonstrated on varied questions</option>
          <option value="no">Still developing</option>
        </Select>}
      </fieldset>)}
    </>}
    {error && <Alert tone="error">{error}</Alert>}
    <ModalActions className="mt-5">
      <Button variant="secondary" disabled={saving} onClick={finish}>{result ? 'Back to queue' : 'Cancel'}</Button>
      {!result && <Button loading={saving} disabled={!ready} onClick={save}>Save and compare</Button>}
    </ModalActions>
  </Modal>
}
