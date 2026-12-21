import { Copy, RefreshCw, Users } from 'lucide-react'
import { useState } from 'react'
import { ApiError, post } from '../lib/api'
import { useApi } from '../lib/hooks'
import { useT } from '../lib/i18n'
import { Alert, Button, Modal, Spinner } from './ui'

interface FamilyCode { student_id: string; student_name: string; code: string; parents: { id: string; full_name: string }[]; can_add_more: boolean }

/**
 * A student's family code: the student (Me > For my parents) or their teacher shows it to a parent, who signs up
 * with it. Staff can replace it if it was shared by mistake.
 */
export function FamilyCodeModal({ studentId, staff, onClose }: { studentId: string; staff?: boolean; onClose: () => void }) {
  const { t } = useT()
  const { data, error, loading, setData } = useApi<FamilyCode>(`/family/code/${studentId}`)
  const [busy, setBusy] = useState(false)
  const [copied, setCopied] = useState(false)
  const [resetError, setResetError] = useState<string | null>(null)

  async function copy() {
    if (!data) return
    await navigator.clipboard?.writeText(data.code).catch(() => undefined)
    setCopied(true)
    setTimeout(() => setCopied(false), 1500)
  }
  async function reset() {
    if (!confirm(t('Make a new code? The old one stops working. Parents already linked stay linked.'))) return
    setBusy(true)
    try { setData(await post<FamilyCode>(`/family/code/${studentId}/reset`)) } catch (e) { setResetError(e instanceof ApiError ? e.message : 'Could not make a new code') } finally { setBusy(false) }
  }

  const title = staff ? t("{name}'s family code", { name: data?.student_name ?? '' }) : t('For my parents')
  return (
    <Modal open onClose={onClose} title={title}>
      {loading && !data ? <Spinner /> : error ? <Alert tone="error">{t(error.message)}</Alert> : data && (
        <div className="space-y-4">
          <p className="text-sm text-[var(--text-secondary)]">
            {staff
              ? 'Give this code to the parent. They choose "Sign up as a parent" on the sign-in page and type it in; their account is then linked to this student.'
              : t('Show this code to your mother, father or guardian. They open Predictara, choose "Sign up as a parent" and type it in. Then they can see your progress and your teacher\'s messages.')}
          </p>
          <div className="flex items-center gap-2">
            <span className="flex-1 select-all rounded-xl bg-black/[0.04] py-3 text-center font-mono text-2xl font-bold tracking-[0.25em] dark:bg-white/[0.06]" aria-label={t('Family code')}>{data.code}</span>
            <Button variant="secondary" size="sm" icon={Copy} onClick={copy}>{copied ? t('Copied') : t('Copy')}</Button>
          </div>
          <div className="rounded-xl border border-black/[0.06] p-3 text-sm dark:border-white/10">
            <p className="flex items-center gap-2 font-medium"><Users className="size-4" /> {t('Linked parents')}</p>
            <p className="mt-1 text-[var(--text-secondary)]">{data.parents.length ? data.parents.map((p) => p.full_name).join(', ') : t('No parent linked yet.')}</p>
          </div>
          {staff && <Button variant="ghost" size="sm" icon={RefreshCw} loading={busy} onClick={reset}>Make a new code</Button>}
          {resetError && <Alert tone="error">{resetError}</Alert>}
          <div className="flex justify-end"><Button onClick={onClose}>{t('Done')}</Button></div>
        </div>
      )}
    </Modal>
  )
}
