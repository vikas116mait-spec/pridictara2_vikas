import { qs } from '../../lib/api'
import { useApi } from '../../lib/hooks'

type Metrics = {compared:number; inconclusive:number; both_gap:number; both_ok:number; missed:number; extra:number;
  agreement:number|null; precision:number|null; recall:number|null}
type Summary = {reports:number; students:number; reviewers:number; topics:Metrics; subjects:Record<string,Metrics>; skills:Record<string,Metrics>}
const percent = (n:number|null) => n == null ? '—' : n+'%'

export default function Benchmark({classId}:{classId:string}) {
  const {data, error} = useApi<Summary>('/moderator/benchmark'+qs({class_id:classId||undefined}),true)
  if (error) return <p role="alert">{error.message}</p>
  if (!data) return null
  const rows: [string,Metrics][] = [['All topics',data.topics],...Object.entries(data.subjects),...Object.entries(data.skills)]
  return <details className="mt-3 border-t border-line pt-3">
    <summary className="cursor-pointer font-semibold">Diagnostic benchmark · {data.students} students · {data.reviewers} reviewers</summary>
    <p className="mt-3 text-muted">Use Check answers before opening a report. Precision shows how many flagged gaps reviewers confirmed. Recall shows how many teacher-identified gaps Predictara found. Inconclusive decisions are excluded.</p>
    {!data.reports ? <p className="mt-2">Waiting for independent teacher judgements.</p> : <div className="mt-3 max-w-full overflow-x-auto">
      <table className="w-full whitespace-nowrap text-left text-xs tabular">
        <thead><tr>{['Group','Compared','Agreement','Precision','Recall','Missed gaps','Extra flags','Inconclusive'].map(h=><th scope="col" key={h} className="p-2">{h}</th>)}</tr></thead>
        <tbody>{rows.map(([name,m])=><tr key={name} className="border-t border-line">
          <th scope="row" className="p-2 capitalize">{name}</th>
          {[m.compared,percent(m.agreement),percent(m.precision),percent(m.recall),m.missed,m.extra,m.inconclusive]
            .map((n,i)=><td key={i} className="p-2">{n}</td>)}
        </tr>)}</tbody>
      </table>
    </div>}
    <p className="mt-2 text-xs text-muted">A dash means there is no denominator. Small samples and repeated reviews of the same student limit how broadly these figures apply.</p>
  </details>
}
