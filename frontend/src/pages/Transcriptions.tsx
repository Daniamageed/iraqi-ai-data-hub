import { useEffect, useState } from 'react'
import { Download } from 'lucide-react'
import { api, url } from '../api'
import { Ar, Loading, Notice, Page, Pager, Status, useDebounced, useLoad } from '../ui'
import type { AudioItem } from './Audio'

type Item = { id: string; title: string; kind: string; status: string; audio_id: string | null; audio_title: string | null; preview: string; source: string | null }
type Full = Item & { text: string; segments: { start?: number; stop?: number; speaker?: string; text: string }[] }

export default function Transcriptions({ admin }: { admin: boolean }) {
  const [q, setQ] = useState('')
  const [status, setStatus] = useState('')
  const [kind, setKind] = useState('')
  const [page, setPage] = useState(1)
  const [selected, setSelected] = useState(() => sessionStorage.getItem('transcript') ?? '')
  const [draft, setDraft] = useState<Full>()
  const [saved, setSaved] = useState('')
  const term = useDebounced(q)
  const filters = { q: term, status, kind }
  const list = useLoad(() => api.get<{ total: number; items: Item[] }>('/transcriptions', { ...filters, page, page_size: 15 }), [filters, page])
  const audio = useLoad(() => api.get<{ items: AudioItem[] }>('/audio', { page_size: 200 }), 'audio')
  useEffect(() => {
    sessionStorage.removeItem('transcript')
    setSaved('')
    if (selected) api.get<Full>(`/transcriptions/${selected}`).then(setDraft, () => setDraft(undefined))
  }, [selected])

  const save = async (changes: object) => {
    try {
      setDraft(await api.patch<Full>(`/transcriptions/${draft!.id}`, changes)); setSaved('Saved'); list.reload()
    } catch (e) { setSaved((e as Error).message) }
  }

  return (
    <Page title="Transcriptions" subtitle="Review, correct and link transcripts. Only existing text is shown; nothing is generated." actions={
      ['txt', 'json', 'jsonl'].map((format) => <a key={format} className="btn" href={url('/transcriptions/export', { format, ...filters })}><Download size={15} />{format.toUpperCase()}</a>)
    }>
      <div className="card grid gap-2 p-3 sm:grid-cols-4">
        <input dir="auto" className="input sm:col-span-2" placeholder="Search transcript content…" aria-label="Search" value={q} onChange={(e) => { setQ(e.target.value); setPage(1) }} />
        <select className="input" aria-label="Status" value={status} onChange={(e) => { setStatus(e.target.value); setPage(1) }}>
          <option value="">Any status</option><option value="draft">Draft</option><option value="in_review">In review</option><option value="verified">Verified</option>
        </select>
        <select className="input" aria-label="Kind" value={kind} onChange={(e) => { setKind(e.target.value); setPage(1) }}>
          <option value="">Transcripts and notes</option><option value="transcript">Transcripts</option><option value="notes">Topic notes</option>
        </select>
      </div>
      <div className="grid gap-4 lg:grid-cols-5">
        <div className="card self-start lg:col-span-2">
          {!list.data ? <Loading error={list.error} /> : (
            <ul className="divide-y divide-slate-100">
              {list.data.items.map((t) => (
                <li key={t.id}>
                  <button className={`w-full cursor-pointer p-3 text-right hover:bg-slate-50 ${t.id === selected ? 'bg-indigo-50' : ''}`} onClick={() => setSelected(t.id)}>
                    <Ar className="font-medium">{t.title}</Ar>
                    <Ar className="line-clamp-2 text-xs text-slate-500">{t.preview}</Ar>
                    <span className="mt-1 flex gap-1"><Status value={t.status} />{t.kind === 'notes' && <Status value="notes" />}{!t.audio_id && <Status value="no audio" />}</span>
                  </button>
                </li>
              ))}
            </ul>
          )}
          <Pager page={page} size={15} total={list.data?.total ?? 0} onChange={setPage} />
        </div>
        <div className="card space-y-3 self-start p-4 lg:sticky lg:top-4 lg:col-span-3">
          {!draft ? <p className="text-sm text-slate-400">Select a transcription.</p> : <>
            <input dir="auto" className="input font-semibold" aria-label="Title" disabled={!admin} value={draft.title} onChange={(e) => setDraft({ ...draft, title: e.target.value })} />
            {draft.audio_id && <audio controls preload="none" className="w-full" src={url(`/audio/${draft.audio_id}/file`)} />}
            <div className="grid gap-2 sm:grid-cols-2">
              <select className="input" aria-label="Linked recording" disabled={!admin} value={draft.audio_id ?? ''} onChange={(e) => save({ audio_id: e.target.value || null })}>
                <option value="">No linked recording</option>
                {audio.data?.items.map((a) => <option key={a.id} value={a.id}>{a.title} ({a.format})</option>)}
              </select>
              <select className="input" aria-label="Status" disabled={!admin} value={draft.status} onChange={(e) => save({ status: e.target.value })}>
                <option value="draft">Draft</option><option value="in_review">In review</option><option value="verified">Verified</option>
              </select>
            </div>
            <textarea dir="auto" lang="ar" rows={16} className="input leading-8" aria-label="Text" readOnly={!admin} value={draft.text} onChange={(e) => setDraft({ ...draft, text: e.target.value })} />
            <p className="text-xs text-slate-400" dir="auto">{draft.source}{draft.segments.some((s) => s.start != null) && ' · has timed segments (editing the text removes them; the imported original is kept)'}</p>
            {saved && <Notice tone={saved === 'Saved' ? 'success' : 'error'}>{saved}</Notice>}
            {admin && <button className="btn btn-primary" onClick={() => save({ title: draft.title, text: draft.text })}>Save changes</button>}
          </>}
        </div>
      </div>
    </Page>
  )
}
