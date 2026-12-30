import { useRef, useState } from 'react'
import { Download, FileText, Upload } from 'lucide-react'
import { api, url } from '../api'
import { Ar, Loading, Modal, Notice, Page, Pager, Status, useDebounced, useLoad } from '../ui'

export type AudioItem = {
  id: string; title: string; format: string; size_bytes: number; duration_seconds: number | null
  collection: string | null; transcriptions: { id: string; title: string; kind: string; status: string }[]
}
const time = (s: number | null) => s == null ? 'unknown length' : `${Math.floor(s / 60)}:${String(Math.round(s % 60)).padStart(2, '0')}`

export default function Audio({ admin }: { admin: boolean }) {
  const [q, setQ] = useState('')
  const [format, setFormat] = useState('')
  const [linked, setLinked] = useState('')
  const [collection, setCollection] = useState('')
  const [page, setPage] = useState(1)
  const [writing, setWriting] = useState<AudioItem>()
  const [text, setText] = useState('')
  const [error, setError] = useState('')
  const file = useRef<HTMLInputElement>(null)
  const term = useDebounced(q)
  const params = { q: term, format, linked, collection, page, page_size: 12 }
  const list = useLoad(() => api.get<{ total: number; items: AudioItem[]; collections: string[] }>('/audio', params), params)

  return (
    <Page title="Audio Library" subtitle="Private recordings. Playback and download require sign-in." actions={admin && <>
      <button className="btn btn-primary" onClick={() => file.current?.click()}><Upload size={15} />Upload WAV / MP3 / M4A</button>
      <input ref={file} hidden type="file" accept=".wav,.mp3,.m4a" onChange={async (e) => {
        const f = e.target.files?.[0]; e.target.value = ''
        if (!f) return
        try { await api.upload('/audio', f); setError(''); list.reload() } catch (err) { setError((err as Error).message) }
      }} />
    </>}>
      {error && <Notice tone="error">{error}</Notice>}
      <div className="card grid gap-2 p-3 sm:grid-cols-4">
        <input dir="auto" className="input" placeholder="Search recordings…" aria-label="Search" value={q} onChange={(e) => { setQ(e.target.value); setPage(1) }} />
        <select className="input" aria-label="Format" value={format} onChange={(e) => { setFormat(e.target.value); setPage(1) }}>
          <option value="">All formats</option><option value="m4a">M4A</option><option value="mp3">MP3</option><option value="wav">WAV</option>
        </select>
        <select className="input" aria-label="Transcription" value={linked} onChange={(e) => { setLinked(e.target.value); setPage(1) }}>
          <option value="">With or without text</option><option value="true">Has transcript or notes</option><option value="false">Not transcribed</option>
        </select>
        <select className="input" aria-label="Collection" value={collection} onChange={(e) => { setCollection(e.target.value); setPage(1) }}>
          <option value="">All collections</option>{list.data?.collections.map((c) => <option key={c}>{c}</option>)}
        </select>
      </div>
      {!list.data ? <Loading error={list.error} /> : (
        <div className="grid gap-3 lg:grid-cols-2">
          {list.data.items.map((a) => (
            <article key={a.id} className="card space-y-2 p-4">
              <Ar className="font-semibold">{a.title}</Ar>
              <p className="text-xs text-slate-500">{a.format.toUpperCase()} · {time(a.duration_seconds)} · {(a.size_bytes / 1048576).toFixed(1)} MB · <bdi>{a.collection}</bdi></p>
              <audio controls preload="none" className="w-full" src={url(`/audio/${a.id}/file`)} />
              <div className="flex flex-wrap items-center gap-2 text-sm">
                {a.transcriptions.map((t) => (
                  <a key={t.id} className="btn" href={`#/transcriptions?${t.id}`} onClick={() => sessionStorage.setItem('transcript', t.id)}>
                    <FileText size={14} />{t.kind === 'notes' ? 'Notes' : 'Transcript'} <Status value={t.status} />
                  </a>
                ))}
                {!a.transcriptions.length && <span className="text-slate-400">Not transcribed yet</span>}
                <span className="flex-1" />
                {admin && <button className="btn" onClick={() => { setWriting(a); setText('') }}>Add transcript</button>}
                <a className="btn" href={url(`/audio/${a.id}/file`, { download: true })} aria-label="Download"><Download size={14} /></a>
              </div>
            </article>
          ))}
        </div>
      )}
      <div className="card"><Pager page={page} size={12} total={list.data?.total ?? 0} onChange={setPage} /></div>
      {writing && (
        <Modal title="New transcript" onClose={() => setWriting(undefined)}>
          <Ar className="mb-2 text-sm text-slate-500">{writing.title}</Ar>
          <audio controls className="mb-3 w-full" src={url(`/audio/${writing.id}/file`)} />
          <textarea dir="auto" lang="ar" rows={10} className="input" placeholder="Type what you hear…" value={text} onChange={(e) => setText(e.target.value)} />
          <div className="mt-3 flex justify-end">
            <button className="btn btn-primary" disabled={!text.trim()} onClick={async () => { await api.post(`/audio/${writing.id}/transcription`, { text }); setWriting(undefined); list.reload() }}>Save draft</button>
          </div>
        </Modal>
      )}
    </Page>
  )
}
