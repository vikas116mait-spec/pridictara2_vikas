import { useState } from 'react'
import { Link } from 'react-router-dom'
import { Network } from 'lucide-react'
import { ErrorState, PageHeader, Spinner } from '../../components/ui'
import { get, post } from '../../lib/api'
import { useApi } from '../../lib/hooks'
import type { Chapter } from '../../lib/types'
import { QuestionDialog } from './CurriculumEditor'
import ReviewDesk, { type ReviewQuestion, type SaveReview } from './ReviewDesk'

const load = (id: string) => get<ReviewQuestion[]>(`/knowledge-graph/questions?chapter_id=${encodeURIComponent(id)}`)

const save: SaveReview = async (q, status, notes) => {
  const res = await post<{ question: ReviewQuestion }>(
    `/knowledge-graph/question/${encodeURIComponent(q.id)}/status`, { status, notes, bloom_level: q.bloom_level, learning_objective: q.learning_objective },
  )
  return res.question
}

export default function TeacherQuestions() {
  const { data, error, reload } = useApi<{ chapters: Chapter[] }>('/knowledge-graph/chapters')
  const [edit, setEdit] = useState<ReviewQuestion | null>(null)
  const [version, setVersion] = useState(0)
  return (
    <>
      <PageHeader eyebrow="Teaching" title="Question bank" subtitle="Check the wording, solve the question and compare your answer with the key."
        action={<Link className="inline-flex items-center gap-2 text-sm font-semibold text-brand-700 dark:text-brand-300" to="/teacher/curriculum"><Network className="size-4" />Curriculum graph</Link>} />
      {error ? <ErrorState error={error} onRetry={reload} /> : !data ? <Spinner /> :
        <ReviewDesk chapters={data.chapters} load={load} save={save} edit={setEdit} version={version} />}
      {edit && <QuestionDialog key={edit.id} chapterId={edit.chapter_id}
        concept={{ id: edit.concept_id, name: edit.concept_name, description: '', status: '' }}
        question={edit} onClose={() => setEdit(null)}
        onSaved={() => { setEdit(null); setVersion(v => v + 1) }} />}
    </>
  )
}
