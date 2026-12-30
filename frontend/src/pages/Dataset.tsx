import { useRef, useState } from 'react'
import { ArrowUpDown, Download, Pencil, Plus, Trash2, Upload } from 'lucide-react'
import { api, url, type Rec, type RecordData } from '../api'
import { Ar, Loading, Modal, Notice, Page, Pager, RecordForm, useDebounced, useLoad } from '../ui'

export default function Dataset({ admin }: { admin: boolean }) {
  const [q, setQ] = useState('')
  const [category, setCategory] = useState('')
  const [dialect, setDialect] = useState('')
  const [sort, setSort] = useState({ sort: 'created_at', order: 'desc' })
  const [page, setPage] = useState(1)
  const [editing, setEditing] = useState<Rec | 'new'>()
  const [removing, setRemoving] = useState<Rec>()
  const [message, setMessage] = useState<{ tone: 'success' | 'error' | 'warn'; text: string }>()
  const file = useRef<HTMLInputElement>(null)
  const term = useDebounced(q)
  const filters = { q: term, category, dialect }
  const list = useLoad(() => api.get<{ total: number; items: Rec[] }>('/records', { ...filters, ...sort, page, page_size: 20 }), [filters, sort, page])
  const facets = useLoad(() => api.get<{ categories: string[]; dialects: string[] }>('/facets'), list.data?.total)

  const header = (label: string, key: string) => (
    <th className="th"><button className="inline-flex cursor-pointer items-center gap-1 uppercase" onClick={() => {
      setSort({ sort: key, order: sort.sort === key && sort.order === 'asc' ? 'desc' : 'asc' }); setPage(1)
    }}>{label}<ArrowUpDown size={12} /></button></th>
  )
  const save = async (data: RecordData) => {
    await (editing === 'new' ? api.post('/records', data) : api.put(`/records/${(editing as Rec).id}`, data))
    setEditing(undefined); list.reload()
  }
  const importFile = async (chosen: File) => {
    try {
      const r = await api.upload<{ added: number; duplicates_skipped: number; error_count: number; errors: string[] }>('/records/import', chosen)
      setMessage({ tone: r.error_count ? 'warn' : 'success', text: `Imported ${r.added}, skipped ${r.duplicates_skipped} duplicate(s), ${r.error_count} error(s). ${r.errors.slice(0, 3).join(' · ')}` })
      list.reload()
    } catch (e) { setMessage({ tone: 'error', text: (e as Error).message }) }
  }

  return (
    <Page title="Dataset Management" subtitle="Search, edit, import and export the official dataset." actions={<>
      {admin && <>
        <button className="btn btn-primary" onClick={() => setEditing('new')}><Plus size={15} />Add record</button>
        <button className="btn" onClick={() => file.current?.click()}><Upload size={15} />Import</button>
        <input ref={file} type="file" hidden accept=".csv,.json,.jsonl,.xlsx" onChange={(e) => { const f = e.target.files?.[0]; if (f) importFile(f); e.target.value = '' }} />
      </>}
      {['csv', 'json', 'jsonl'].map((format) => (
        <a key={format} className="btn" href={url('/records/export', { format, ...filters })}><Download size={15} />{format.toUpperCase()}</a>
      ))}
    </>}>
      {message && <Notice tone={message.tone}>{message.text}</Notice>}
      <div className="card">
        <div className="grid gap-2 border-b border-slate-100 p-3 sm:grid-cols-4">
          <input dir="auto" className="input sm:col-span-2" placeholder="Search words or meanings…" aria-label="Search" value={q} onChange={(e) => { setQ(e.target.value); setPage(1) }} />
          <select className="input" aria-label="Category" value={category} onChange={(e) => { setCategory(e.target.value); setPage(1) }}>
            <option value="">All categories</option><option value="__none__">Uncategorised</option>
            {facets.data?.categories.map((c) => <option key={c}>{c}</option>)}
          </select>
          <select className="input" aria-label="Dialect" value={dialect} onChange={(e) => { setDialect(e.target.value); setPage(1) }}>
            <option value="">All dialects</option>
            {facets.data?.dialects.map((d) => <option key={d}>{d}</option>)}
          </select>
        </div>
        {!list.data ? <Loading error={list.error} /> : (
          <div className="overflow-x-auto">
            <table className="w-full min-w-[800px]">
              <thead className="border-b border-slate-100"><tr>
                {header('Word', 'word')}{header('Meaning', 'meaning')}<th className="th">Example</th><th className="th">Category / dialect</th>{header('Added', 'created_at')}<th />
              </tr></thead>
              <tbody className="divide-y divide-slate-50">
                {list.data.items.map((r) => (
                  <tr key={r.id} className="hover:bg-slate-50/60">
                    <td className="td font-semibold"><Ar>{r.word}</Ar></td>
                    <td className="td max-w-64"><Ar className="line-clamp-3">{r.meaning}</Ar></td>
                    <td className="td max-w-72 text-slate-500"><Ar className="line-clamp-3">{r.example}</Ar></td>
                    <td className="td text-xs text-slate-500"><Ar>{r.category}</Ar>{r.dialect}</td>
                    <td className="td whitespace-nowrap text-xs text-slate-400" title={r.source ?? ''}>{new Date(r.created_at).toLocaleDateString()}</td>
                    <td className="td whitespace-nowrap">{admin && <>
                      <button className="btn mr-1" aria-label={`Edit ${r.word}`} onClick={() => setEditing(r)}><Pencil size={14} /></button>
                      <button className="btn btn-danger" aria-label={`Delete ${r.word}`} onClick={() => setRemoving(r)}><Trash2 size={14} /></button>
                    </>}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        <Pager page={page} size={20} total={list.data?.total ?? 0} onChange={setPage} />
      </div>
      {editing && (
        <Modal title={editing === 'new' ? 'Add record' : 'Edit record'} onClose={() => setEditing(undefined)}>
          <RecordForm initial={editing === 'new' ? { dialect: 'Iraqi Arabic' } : editing} onSave={save} onCancel={() => setEditing(undefined)} />
          {editing !== 'new' && editing.source && <p className="mt-3 text-xs text-slate-400" dir="auto">Source: {editing.source}</p>}
        </Modal>
      )}
      {removing && (
        <Modal title="Delete record?" onClose={() => setRemoving(undefined)}>
          <p className="mb-4 text-sm">This permanently deletes <strong dir="rtl" lang="ar">{removing.word}</strong> from the dataset.</p>
          <div className="flex justify-end gap-2">
            <button className="btn" onClick={() => setRemoving(undefined)}>Cancel</button>
            <button className="btn btn-danger" onClick={async () => { await api.del(`/records/${removing.id}`); setRemoving(undefined); list.reload() }}>Delete</button>
          </div>
        </Modal>
      )}
    </Page>
  )
}
