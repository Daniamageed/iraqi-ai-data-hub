import { useState } from 'react'
import { Download, Eye } from 'lucide-react'
import { api, type Rec } from '../api'
import { Ar, Notice, Page, useLoad } from '../ui'

type Report = {
  export_date: string; total_records: number; accepted_records: number; rejected_records: number; duplicate_records: number
  missing_fields: Record<string, number>; rejection_reasons: Record<string, number>; split_sizes?: Record<string, number>
}

export default function Prep({ admin }: { admin: boolean }) {
  const [form, setForm] = useState({ q: '', category: '', dialect: '', format: 'jsonl', clean: true, remove_duplicates: true, split: true, train: 80, validation: 10, test: 10, seed: 42 })
  const [require, setRequire] = useState<string[]>(['meaning'])
  const [picked, setPicked] = useState<Rec[]>([])
  const [result, setResult] = useState<{ report: Report; sample: Rec[] }>()
  const [error, setError] = useState('')
  const facets = useLoad(() => api.get<{ categories: string[]; dialects: string[] }>('/facets'), 'facets')
  const found = useLoad(() => api.get<{ items: Rec[] }>('/records', { q: form.q, category: form.category, dialect: form.dialect, page_size: 30 }), [form.q, form.category, form.dialect])
  const history = useLoad(() => api.get<{ id: string; created_at: string; format: string; report: Report }[]>('/prep/history'), 'history')
  const set = (changes: Partial<typeof form>) => { setForm({ ...form, ...changes }); setResult(undefined) }
  const sum = form.train + form.validation + form.test
  const body = () => ({
    ids: picked.length ? picked.map((r) => r.id) : null,
    q: picked.length ? null : form.q || null, category: picked.length ? null : form.category || null, dialect: picked.length ? null : form.dialect || null,
    require, clean: form.clean, remove_duplicates: form.remove_duplicates, split: form.split, seed: form.seed, format: form.format,
    ratios: form.split ? [form.train / 100, form.validation / 100, form.test / 100] : [0.8, 0.1, 0.1],
  })
  const run = async (work: () => Promise<unknown>) => { try { setError(''); await work() } catch (e) { setError((e as Error).message) } }

  return (
    <Page title="Model Preparation" subtitle="Select, clean, validate and split data for training.">
      <Notice>This prepares data files. It does not train a model.</Notice>
      <div className="grid gap-4 lg:grid-cols-2">
        <section className="card space-y-3 p-4">
          <h2 className="font-semibold">1. Select records</h2>
          <input dir="auto" className="input" placeholder="Filter by word or meaning" value={form.q} onChange={(e) => set({ q: e.target.value })} />
          <div className="grid grid-cols-2 gap-2">
            <select className="input" aria-label="Category" value={form.category} onChange={(e) => set({ category: e.target.value })}><option value="">All categories</option>{facets.data?.categories.map((c) => <option key={c}>{c}</option>)}</select>
            <select className="input" aria-label="Dialect" value={form.dialect} onChange={(e) => set({ dialect: e.target.value })}><option value="">All dialects</option>{facets.data?.dialects.map((c) => <option key={c}>{c}</option>)}</select>
          </div>
          <p className="text-xs text-slate-500">{picked.length ? `${picked.length} hand-picked record(s); filters are ignored.` : 'All records matching the filters. Tick rows to hand-pick instead.'}
            {!!picked.length && <button className="ml-2 cursor-pointer text-indigo-600" onClick={() => { setPicked([]); setResult(undefined) }}>Clear</button>}</p>
          <ul className="max-h-64 divide-y divide-slate-50 overflow-auto rounded-lg border border-slate-100">
            {found.data?.items.map((r) => (
              <li key={r.id}><label className="flex cursor-pointer items-center gap-2 px-3 py-1.5 text-sm">
                <input type="checkbox" checked={picked.some((p) => p.id === r.id)} onChange={(e) => { setPicked(e.target.checked ? [...picked, r] : picked.filter((p) => p.id !== r.id)); setResult(undefined) }} />
                <Ar className="flex-1 font-medium">{r.word}</Ar><Ar className="flex-1 truncate text-slate-500">{r.meaning}</Ar>
              </label></li>
            ))}
          </ul>
        </section>
        <section className="card space-y-4 p-4 text-sm">
          <h2 className="font-semibold">2. Clean, validate and split</h2>
          <div className="flex flex-wrap gap-4">
            {([['clean', 'Clean text'], ['remove_duplicates', 'Remove duplicates'], ['split', 'Train / validation / test split']] as const).map(([k, label]) => (
              <label key={k} className="flex items-center gap-1.5"><input type="checkbox" checked={form[k]} onChange={(e) => set({ [k]: e.target.checked })} />{label}</label>
            ))}
          </div>
          <div className="flex flex-wrap gap-4"><span className="text-slate-500">Require:</span>
            {['meaning', 'example', 'category', 'dialect'].map((f) => (
              <label key={f} className="flex items-center gap-1.5"><input type="checkbox" checked={require.includes(f)} onChange={(e) => { setRequire(e.target.checked ? [...require, f] : require.filter((x) => x !== f)); setResult(undefined) }} />{f}</label>
            ))}
          </div>
          {form.split && <>
            <div className="grid grid-cols-4 gap-2">
              {(['train', 'validation', 'test', 'seed'] as const).map((k) => (
                <label key={k} className="capitalize">{k}{k !== 'seed' && ' %'}<input type="number" min={0} className="input mt-1" value={form[k]} onChange={(e) => set({ [k]: Number(e.target.value) })} /></label>
              ))}
            </div>
            {sum !== 100 && <Notice tone="error">Ratios add up to {sum}%, not 100%.</Notice>}
          </>}
          <label className="block">Format<select className="input mt-1" value={form.format} onChange={(e) => set({ format: e.target.value })}><option value="jsonl">JSONL</option><option value="json">JSON</option><option value="csv">CSV</option></select></label>
          <div className="flex gap-2">
            <button className="btn" disabled={form.split && sum !== 100} onClick={() => run(async () => setResult(await api.post('/prep/preview', body())))}><Eye size={15} />Validate and preview</button>
            {admin && <button className="btn btn-primary" disabled={!result?.report.accepted_records} onClick={() => run(async () => { await api.downloadPost('/prep/export', body(), 'prepared-dataset.zip'); history.reload() })}><Download size={15} />Export ZIP</button>}
          </div>
          {error && <Notice tone="error">{error}</Notice>}
        </section>
      </div>
      {result && (
        <section className="card p-4">
          <h2 className="mb-3 font-semibold">Export report</h2>
          <div className="grid gap-3 sm:grid-cols-4">
            {([['Total', result.report.total_records], ['Accepted', result.report.accepted_records], ['Rejected', result.report.rejected_records], ['Duplicates', result.report.duplicate_records]] as const).map(([k, v]) => (
              <div key={k} className="rounded-lg bg-slate-50 p-3"><div className="text-xs text-slate-500">{k}</div><div className="text-xl font-semibold">{v.toLocaleString()}</div></div>
            ))}
          </div>
          <p className="mt-3 text-sm text-slate-500">
            {result.report.split_sizes && `Split: ${Object.entries(result.report.split_sizes).map(([k, v]) => `${k} ${v}`).join(' · ')}. `}
            Missing fields: {Object.entries(result.report.missing_fields).map(([k, v]) => `${k} ${v}`).join(', ') || 'none'}.
            {Object.entries(result.report.rejection_reasons).map(([k, v]) => ` ${k}: ${v}.`)}
          </p>
        </section>
      )}
      {!!history.data?.length && (
        <section className="card p-4 text-sm">
          <h2 className="mb-2 font-semibold">Past exports</h2>
          <ul>{history.data.map((e) => <li key={e.id} className="py-1">{new Date(e.created_at).toLocaleString()} · {e.format.toUpperCase()} · {e.report.accepted_records} accepted of {e.report.total_records}</li>)}</ul>
        </section>
      )}
    </Page>
  )
}
