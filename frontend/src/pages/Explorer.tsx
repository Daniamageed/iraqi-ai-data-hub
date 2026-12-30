import { useState } from 'react'
import { Search } from 'lucide-react'
import { api, type Rec } from '../api'
import { Ar, Loading, Notice, Page } from '../ui'

type Doc = { id: string; kind: string; title: string | null; url: string | null; snippet: string }

const Card = ({ r, onRelated }: { r: Rec; onRelated: (r: Rec) => void }) => (
  <article className="card space-y-1 p-4">
    <Ar className="text-lg font-semibold">{r.word}</Ar>
    <Ar>{r.meaning}</Ar>
    {r.example && <Ar className="text-sm text-slate-500">{r.example}</Ar>}
    <div className="flex items-center justify-between pt-1 text-xs text-slate-400">
      <span>{r.dialect} · match {Math.round((r.score ?? 0) * 100)}%</span>
      <button className="btn" onClick={() => onRelated(r)}>Related words</button>
    </div>
  </article>
)

export default function Explorer() {
  const [q, setQ] = useState('')
  const [title, setTitle] = useState('')
  const [results, setResults] = useState<{ mode: string; results: Rec[] }>()
  const [docs, setDocs] = useState<Doc[]>([])
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const run = async (work: () => Promise<void>) => {
    setBusy(true); setError('')
    try { await work() } catch (e) { setError((e as Error).message) } finally { setBusy(false) }
  }
  const search = () => run(async () => {
    setTitle(`Results for “${q}”`)
    setResults(await api.get('/explore/search', { q, limit: 24 }))
    setDocs(q.trim().length > 1 ? (await api.get<{ results: Doc[] }>('/explore/corpus', { q })).results : [])
  })
  const related = (r: Rec) => run(async () => {
    setTitle(`Related to “${r.word}”`); setDocs([])
    setResults(await api.get(`/explore/related/${r.id}`))
    window.scrollTo(0, 0)
  })
  return (
    <Page title="Data Explorer" subtitle="Search by word, meaning or description.">
      <form className="card flex gap-2 p-3" onSubmit={(e) => { e.preventDefault(); if (q.trim()) search() }}>
        <input dir="auto" className="input" placeholder="شلونك · غداً · طعام بغدادي" aria-label="Search query" value={q} onChange={(e) => setQ(e.target.value)} />
        <button className="btn btn-primary"><Search size={15} />Search</button>
      </form>
      {error && <Notice tone="error">{error}</Notice>}
      {results && (
        <Notice>{results.mode === 'semantic' ? 'Semantic search (embeddings).' : 'Keyword search: matches shared words, not meaning. Enable semantic search in Settings.'}</Notice>
      )}
      {busy ? <Loading /> : results && <>
        <h2 className="font-semibold" dir="auto">{title} ({results.results.length})</h2>
        <div className="grid gap-3 md:grid-cols-2 xl:grid-cols-3">{results.results.map((r) => <Card key={r.id} r={r} onRelated={related} />)}</div>
        {!!docs.length && <>
          <h2 className="font-semibold">Found in the text corpus</h2>
          <ul className="card divide-y divide-slate-100">
            {docs.map((d) => (
              <li key={d.id} className="p-3 text-sm">
                <Ar className="font-medium">{/^https?:\/\//.test(d.url ?? '') ? <a className="text-indigo-700" href={d.url!} target="_blank" rel="noreferrer noopener">{d.title || d.url}</a> : d.title}</Ar>
                <Ar className="text-slate-500">…{d.snippet}…</Ar>
              </li>
            ))}
          </ul>
        </>}
      </>}
    </Page>
  )
}
