import { useState } from 'react'
import { Download, RefreshCw } from 'lucide-react'
import { api, save, type Rec, type RecordData } from '../api'
import { Ar, Loading, Modal, Page, Pager, RecordForm, Status, useLoad } from '../ui'

type Report = {
  total: number; score: number; completeness: number; multiple_meanings: number
  statuses: Record<string, number>; missing: Record<string, number>; flagged_total: number
  flagged: { id: string; word: string; status: string; issues: string[] }[]
  import_report: { created_at: string; summary: Record<string, number>; issues: { file: string; message: string }[] } | null
}

export default function Quality({ admin }: { admin: boolean }) {
  const [status, setStatus] = useState('')
  const [page, setPage] = useState(1)
  const [editing, setEditing] = useState<Rec>()
  const report = useLoad(() => api.get<Report>('/quality', { status, page }), [status, page])
  const d = report.data
  if (!d) return <Loading error={report.error} />
  return (
    <Page title="Data Quality" subtitle="Duplicates, missing fields and invalid entries across the dataset." actions={<>
      <button className="btn" onClick={report.reload}><RefreshCw size={15} />Re-check</button>
      {admin && <button className="btn btn-primary" onClick={async () => save(new Blob([JSON.stringify(await api.post('/quality/reports'), null, 2)]), 'quality-report.json')}><Download size={15} />Save report</button>}
    </>}>
      <div className="grid gap-3 sm:grid-cols-3 lg:grid-cols-5">
        <div className="card p-4"><div className="text-sm text-slate-500">Quality score</div><div className="text-2xl font-semibold">{d.score}%</div><div className="text-xs text-slate-400">70% completeness + 30% valid records</div></div>
        {Object.entries(d.statuses).map(([k, v]) => (
          <button key={k} className={`card cursor-pointer p-4 text-left ${status === k ? 'ring-2 ring-indigo-500' : ''}`} onClick={() => { setStatus(status === k ? '' : k); setPage(1) }}>
            <Status value={k} /><div className="mt-2 text-2xl font-semibold">{v.toLocaleString()}</div>
          </button>
        ))}
      </div>
      <div className="card p-4 text-sm">
        <strong>Missing fields: </strong>{Object.entries(d.missing).map(([k, v]) => `${k} ${v.toLocaleString()}`).join(' · ')}
        <span className="text-slate-500"> · {d.multiple_meanings} headwords have more than one meaning (kept; may be legitimate)</span>
      </div>
      <div className="card overflow-x-auto">
        <table className="w-full">
          <thead className="border-b border-slate-100"><tr><th className="th">Word</th><th className="th">Status</th><th className="th">Issues</th><th /></tr></thead>
          <tbody className="divide-y divide-slate-50">
            {d.flagged.map((f) => (
              <tr key={f.id}><td className="td font-semibold"><Ar>{f.word}</Ar></td><td className="td"><Status value={f.status} /></td><td className="td text-slate-500">{f.issues.join('; ')}</td>
                <td className="td">{admin && <button className="btn" onClick={async () => setEditing(await api.get<Rec>(`/records/${f.id}`))}>Correct</button>}</td></tr>
            ))}
          </tbody>
        </table>
        <Pager page={page} size={25} total={d.flagged_total} onChange={setPage} />
      </div>
      {d.import_report && (
        <details className="card p-4">
          <summary className="cursor-pointer font-semibold">Last import report — {d.import_report.issues.length} issue(s), {new Date(d.import_report.created_at).toLocaleString()}</summary>
          <p className="my-2 text-sm text-slate-500">{Object.entries(d.import_report.summary).map(([k, v]) => `${k.replace(/_/g, ' ')}: ${v}`).join(' · ')}</p>
          <ul className="max-h-96 divide-y divide-slate-100 overflow-auto text-sm">
            {d.import_report.issues.map((i, n) => <li key={n} className="py-2"><Ar className="font-medium">{i.file}</Ar><span className="text-slate-500">{i.message}</span></li>)}
          </ul>
        </details>
      )}
      {editing && (
        <Modal title="Correct record" onClose={() => setEditing(undefined)}>
          <RecordForm initial={editing} onCancel={() => setEditing(undefined)} onSave={async (data: RecordData) => { await api.put(`/records/${editing.id}`, data); setEditing(undefined); report.reload() }} />
        </Modal>
      )}
    </Page>
  )
}
