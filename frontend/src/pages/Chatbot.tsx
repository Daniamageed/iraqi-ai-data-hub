import { useEffect, useRef, useState } from 'react'
import { Bot, Check, Copy, Download, Loader2, MessageSquarePlus, Paperclip, Pencil, Send, Trash2, X } from 'lucide-react'
import { api, save, type RecordData } from '../api'
import { Ar, Modal, Notice, RecordForm, Status, useLoad } from '../ui'

type Pending = { id: string; data: RecordData; status: string; issues: string[]; review_state: string }
type Message = { id: string; role: string; content: string; meta: { errors?: string[]; engine?: string; model?: string; file?: string }; records: Pending[] }

const EXAMPLES = [
  'شلونك معناها كيف حالك، باچر معناها غداً، هواية معناها كثير.',
  '| Word | Meaning | Category |\n|---|---|---|\n| شكو | ماذا يوجد | Expression |\n| زين | جيد | Adjective |',
  'The Iraqi word باچر is commonly used to refer to tomorrow.',
]

const exportText = (records: RecordData[], format: string) => {
  if (format === 'json') return JSON.stringify({ records }, null, 2)
  if (format === 'jsonl') return records.map((r) => JSON.stringify(r)).join('\n')
  const columns = ['word', 'meaning', 'dialect', 'category', 'example', 'source'] as const
  const cell = (v: string | null | undefined) => `"${(v ?? '').replace(/^([=+\-@])/, "'$1").replace(/"/g, '""')}"`
  return '\ufeff' + [columns.join(','), ...records.map((r) => columns.map((c) => cell(r[c])).join(','))].join('\n')
}

function Result({ message, admin, refresh }: { message: Message; admin: boolean; refresh: () => void }) {
  const [view, setView] = useState<'records' | 'json'>('records')
  const [editing, setEditing] = useState<Pending>()
  const [note, setNote] = useState('')
  const [copied, setCopied] = useState(false)
  const data = message.records.filter((r) => r.review_state !== 'rejected').map((r) => r.data)
  const ready = message.records.filter((r) => r.review_state === 'pending' && ['valid', 'needs_review'].includes(r.status))
  const approve = async (ids: string[], allow_duplicates = false) => {
    const result = await api.post<{ saved: string[]; skipped: { reason: string }[] }>('/chat/pending/approve', { ids, allow_duplicates })
    setNote(`Saved ${result.saved.length} record(s)` + (result.skipped.length ? `; skipped ${result.skipped.length}: ${result.skipped[0].reason}` : ''))
    refresh()
  }
  return (
    <div className="mt-3 overflow-hidden rounded-xl border border-slate-200">
      <div className="flex flex-wrap items-center gap-2 border-b border-slate-100 bg-slate-50 p-2">
        {(['records', 'json'] as const).map((v) => <button key={v} className={`btn ${view === v ? 'btn-primary' : ''}`} onClick={() => setView(v)}>{v === 'json' ? 'JSON preview' : 'Review'}</button>)}
        <span className="flex-1" />
        <button className="btn" onClick={() => navigator.clipboard.writeText(exportText(data, 'json')).then(() => setCopied(true))}>{copied ? <Check size={14} /> : <Copy size={14} />}Copy JSON</button>
        {['json', 'jsonl', 'csv'].map((f) => <button key={f} className="btn" onClick={() => save(new Blob([exportText(data, f)], { type: 'text/plain;charset=utf-8' }), `records.${f}`)}><Download size={14} />{f.toUpperCase()}</button>)}
      </div>
      {view === 'json'
        ? <pre className="max-h-96 overflow-auto bg-slate-900 p-4 text-xs leading-6 text-slate-100" dir="ltr">{exportText(data, 'json')}</pre>
        : (
          <ul className="max-h-[28rem] divide-y divide-slate-100 overflow-auto">
            {message.records.map((r) => (
              <li key={r.id} className={`flex flex-wrap items-start gap-3 p-3 ${r.review_state === 'rejected' ? 'opacity-40' : ''}`}>
                <div className="min-w-0 flex-1">
                  <div className="grid gap-x-3 sm:grid-cols-2"><Ar className="font-semibold">{r.data.word}</Ar><Ar>{r.data.meaning}</Ar></div>
                  {r.data.example && <Ar className="text-xs text-slate-500">{r.data.example}</Ar>}
                  <div className="mt-1 flex flex-wrap items-center gap-2 text-xs text-slate-500">
                    <Status value={r.review_state === 'pending' ? r.status : r.review_state} />
                    <span>{r.data.category ?? 'no category'} · {r.data.dialect ?? 'no dialect'}</span>
                    {r.review_state === 'pending' && r.issues.map((i) => <span key={i} className="text-amber-700">{i}</span>)}
                  </div>
                </div>
                {admin && r.review_state !== 'approved' && (
                  <div className="flex gap-1">
                    <button className="btn" aria-label="Edit" onClick={() => setEditing(r)}><Pencil size={14} /></button>
                    {r.review_state === 'pending' && <>
                      {r.status !== 'invalid' && <button className="btn" aria-label="Approve" onClick={() => approve([r.id], r.status === 'duplicate')}>{r.status === 'duplicate' ? 'Save anyway' : <Check size={14} />}</button>}
                      <button className="btn btn-danger" aria-label="Reject" onClick={() => api.post('/chat/pending/reject', { ids: [r.id] }).then(refresh)}><X size={14} /></button>
                    </>}
                  </div>
                )}
              </li>
            ))}
          </ul>
        )}
      {admin && (
        <div className="flex flex-wrap items-center gap-3 border-t border-slate-100 p-3">
          <button className="btn btn-primary" disabled={!ready.length} onClick={() => approve(ready.map((r) => r.id))}>Save to Dataset ({ready.length})</button>
          <span className="text-xs text-slate-500">{note || 'Only records you approve enter the dataset.'}</span>
        </div>
      )}
      {editing && (
        <Modal title="Edit generated record" onClose={() => setEditing(undefined)}>
          <RecordForm initial={editing.data} onCancel={() => setEditing(undefined)} onSave={async (d) => { await api.put(`/chat/pending/${editing.id}`, d); setEditing(undefined); refresh() }} />
        </Modal>
      )}
    </div>
  )
}

export default function Chatbot({ admin }: { admin: boolean }) {
  const [session, setSession] = useState('')
  const [messages, setMessages] = useState<Message[]>([])
  const [text, setText] = useState('')
  const [engine, setEngine] = useState('auto')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const file = useRef<HTMLInputElement>(null)
  const end = useRef<HTMLDivElement>(null)
  const llm = useLoad(() => api.get<{ configured: boolean; model: string }>('/chat/status'), 'llm')
  const sessions = useLoad(() => api.get<{ id: string; title: string }[]>('/chat/sessions'), 'sessions')
  const open = async (id: string) => { setSession(id); setError(''); setMessages(id ? await api.get<Message[]>(`/chat/sessions/${id}`) : []) }
  useEffect(() => { end.current?.scrollIntoView({ block: 'nearest' }) }, [messages.length, busy])
  if (!admin) return <Notice tone="warn">The chatbot writes to the review queue and is available to administrators only.</Notice>

  const submit = async (attachment?: File) => {
    if (busy || (!attachment && !text.trim())) return
    setBusy(true); setError('')
    try {
      const id = session || (await api.post<{ id: string }>('/chat/sessions')).id
      setSession(id)
      const added = attachment
        ? await api.upload<Message[]>(`/chat/sessions/${id}/files`, attachment, { engine })
        : await api.post<Message[]>(`/chat/sessions/${id}/messages`, { content: text, engine })
      setMessages((m) => [...m, ...added])
      if (!attachment) setText('')
      sessions.reload()
    } catch (e) { setError((e as Error).message) } finally { setBusy(false) }
  }

  return (
    <div className="mx-auto flex max-w-7xl flex-col gap-4 lg:h-[calc(100vh-4rem)] lg:flex-row">
      <aside className="card flex max-h-48 flex-col p-3 lg:max-h-none lg:w-60">
        <button className="btn btn-primary mb-2" onClick={() => open('')}><MessageSquarePlus size={15} />New chat</button>
        <ul className="flex-1 space-y-1 overflow-y-auto">
          {sessions.data?.map((s) => (
            <li key={s.id} className="flex items-center gap-1">
              <button dir="auto" className={`min-w-0 flex-1 cursor-pointer truncate rounded-lg px-2 py-1.5 text-start text-sm ${s.id === session ? 'bg-indigo-50 text-indigo-700' : 'hover:bg-slate-50'}`} onClick={() => open(s.id)}>{s.title}</button>
              <button className="cursor-pointer p-1 text-slate-300 hover:text-rose-600" aria-label={`Delete chat ${s.title}`} onClick={async () => {
                if (!confirm('Delete this chat and its unsaved records?')) return
                await api.del(`/chat/sessions/${s.id}`); if (s.id === session) open(''); sessions.reload()
              }}><Trash2 size={14} /></button>
            </li>
          ))}
        </ul>
      </aside>
      <section className="card flex min-h-[70vh] min-w-0 flex-1 flex-col overflow-hidden">
        <header className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-100 bg-gradient-to-r from-indigo-50 to-violet-50 p-4">
          <div>
            <h1 className="flex items-center gap-2 text-lg font-semibold"><Bot className="text-indigo-600" />AI Data Chatbot</h1>
            <p className="text-xs text-slate-500">
              {llm.data?.configured ? `AI model: ${llm.data.model}` : 'No AI key configured: using the built-in parser (tables, JSON, and “word معناها meaning” pairs).'}
            </p>
          </div>
          <select className="input w-auto" aria-label="Engine" value={engine} onChange={(e) => setEngine(e.target.value)}>
            <option value="auto">Auto</option><option value="rules">Built-in parser</option><option value="llm" disabled={!llm.data?.configured}>AI model</option>
          </select>
        </header>
        <div className="flex-1 space-y-4 overflow-y-auto p-4">
          {!messages.length && (
            <div className="mx-auto max-w-lg pt-8 text-center">
              <p className="mb-4 text-slate-500">Paste text, a table or word–meaning pairs, or attach a file. You review every record before it is saved.</p>
              {EXAMPLES.map((x) => <button key={x} dir="auto" className="btn mb-2 w-full whitespace-pre-line text-start" onClick={() => setText(x)}>{x}</button>)}
            </div>
          )}
          {messages.map((m) => (
            <div key={m.id} className={m.role === 'user' ? 'flex justify-end' : ''}>
              <div className={m.role === 'user' ? 'max-w-[85%] rounded-2xl rounded-br-sm bg-indigo-600 px-4 py-2.5 text-sm text-white' : 'text-sm'}>
                {m.meta.file && <div className="mb-1 flex items-center gap-1 text-xs opacity-80"><Paperclip size={12} />{m.meta.file}</div>}
                <div dir="auto" className="max-h-60 overflow-auto whitespace-pre-wrap">{m.content}</div>
                {!!m.meta.errors?.length && <div className="mt-2"><Notice tone="warn">{m.meta.errors.slice(0, 6).map((e) => <div key={e} dir="auto">{e}</div>)}{m.meta.errors.length > 6 && `…and ${m.meta.errors.length - 6} more`}</Notice></div>}
                {m.records.length > 0 && <Result message={m} admin={admin} refresh={() => open(session)} />}
              </div>
            </div>
          ))}
          {busy && <div className="flex items-center gap-2 text-sm text-slate-400"><Loader2 className="animate-spin" size={16} />Transforming…</div>}
          <div ref={end} />
        </div>
        {error && <div className="px-4"><Notice tone="error">{error}</Notice></div>}
        <form className="flex items-end gap-2 border-t border-slate-100 p-3" onSubmit={(e) => { e.preventDefault(); submit() }}>
          <button type="button" className="btn" aria-label="Attach file" onClick={() => file.current?.click()}><Paperclip size={16} /></button>
          <input ref={file} hidden type="file" accept=".txt,.md,.csv,.json,.jsonl,.xlsx" onChange={(e) => { const f = e.target.files?.[0]; e.target.value = ''; if (f) submit(f) }} />
          <textarea dir="auto" rows={3} className="input resize-none" aria-label="Message" placeholder="Type or paste data… (Ctrl+Enter to send)" value={text}
            onChange={(e) => setText(e.target.value)} onKeyDown={(e) => { if (e.key === 'Enter' && (e.ctrlKey || e.metaKey)) { e.preventDefault(); submit() } }} />
          <button className="btn btn-primary" disabled={busy || !text.trim()}><Send size={16} />Send</button>
        </form>
      </section>
    </div>
  )
}
