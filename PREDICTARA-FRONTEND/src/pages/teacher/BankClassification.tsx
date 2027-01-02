import { useEffect, useRef, useState } from 'react'
import { Alert, Button, Card, ProgressBar, Select } from '../../components/ui'
import { post, qs } from '../../lib/api'
import { useApi } from '../../lib/hooks'

type Progress = {total:number; confirmed:number; suggested:number; remaining:number; batch_size:number; ids:string[]}

export default function BankClassification({chapter, refresh}: {chapter:string; refresh:()=>void}) {
  const [open, setOpen] = useState(false)
  const [all, setAll] = useState(false)
  const [running, setRunning] = useState(false)
  const [message, setMessage] = useState('')
  const [error, setError] = useState('')
  const stop = useRef(false)
  const pending = useRef(false)
  const path = '/knowledge-graph/bloom/batch' + qs({chapter_id: all ? undefined : chapter})
  const status = useApi<Progress>(open ? path : null, true)
  const current = status.data
  useEffect(() => () => { stop.current = true }, [])

  async function classify() {
    if (!current || pending.current) return
    pending.current = true
    stop.current = false
    setError('')
    setMessage('')
    setRunning(true)
    let saved = 0
    try {
      let ids = current.ids
      while (!stop.current && ids.length) {
        const batch = ids.slice(0,current.batch_size)
        const next = await post<{saved:number}>(path,batch)
        saved += next.saved
        ids = ids.slice(batch.length)
        status.setData({...current,ids,remaining:ids.length,suggested:current.suggested+saved})
        if (!ids.length) break
        // Leave room for other Gemini features and stop cleanly between requests.
        for (let i=0; i<28 && !stop.current; ++i) await new Promise(resolve => window.setTimeout(resolve,250))
      }
      setMessage((stop.current ? 'Paused. ' : 'Finished. ') + saved + ' new suggestions saved. Use To review to confirm or edit them.')
    } catch (e) { setError(e instanceof Error ? e.message : 'Paused. Resume when Gemini is available.') }
    finally {
      pending.current = false
      setRunning(false)
      if (!stop.current || saved) { void status.reload(); refresh() }
    }
  }
  return <Card className="space-y-3 p-4 text-sm">
    <button type="button" className="flex min-h-10 w-full items-center justify-between gap-3 text-left font-bold"
      aria-expanded={open} disabled={running} onClick={() => setOpen(!open)}>
      Classify questions with Gemini <span>{running ? 'Running' : open ? '−' : '+'}</span>
    </button>
    {open && <>
      <Select label="Test and practice questions to classify" value={all?'all':'one'} disabled={running}
        onChange={e=>{setAll(e.target.value==='all'); setError(''); setMessage('')}}>
        <option value="one">Selected chapter</option><option value="all">Entire available question bank</option>
      </Select>
      {status.error && <Alert tone="error">{status.error.message}</Alert>}
      {current && <>
        <p aria-live="polite">{current.total} questions · {current.confirmed} confirmed · {current.suggested} suggested · {current.remaining} left</p>
        <ProgressBar value={current.total ? 1-current.remaining/current.total : 0} label="Classification progress" />
        <p className="text-muted">Gemini receives question text and choices. Teachers must confirm each suggestion before it changes tests or practice. Keep this page open. Saved batches are skipped when you resume.</p>
        <p className="text-muted">About {Math.ceil(current.remaining/current.batch_size)} requests remaining. Gemini usage limits and charges may apply.</p>
        {running ? <Button variant="secondary" onClick={()=>{stop.current = true; setMessage('Pausing after this batch…')}}>Pause</Button>
          : current.remaining > 0 && <Button disabled={status.loading} onClick={classify}>{current.suggested ? 'Resume classification' : 'Start classification'}</Button>}
      </>}
      {message && <p role="status">{message}</p>}
      {error && <Alert tone="warning">{error}</Alert>}
    </>}
  </Card>
}
