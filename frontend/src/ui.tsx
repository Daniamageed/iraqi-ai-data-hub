import { useCallback, useEffect, useState, type ReactNode } from 'react'
import { AlertTriangle, CheckCircle2, ChevronLeft, ChevronRight, Copy, Loader2, X, XCircle } from 'lucide-react'
import type { RecordData } from './api'

/** Loads data and reloads whenever `key` changes. */
export function useLoad<T>(load: () => Promise<T>, key: unknown) {
  const [data, setData] = useState<T>()
  const [error, setError] = useState('')
  const [tick, setTick] = useState(0)
  const stamp = JSON.stringify(key)
  useEffect(() => {
    let live = true
    load().then((d) => live && (setData(d), setError('')), (e) => live && setError(e.message))
    return () => { live = false }
  }, [stamp, tick])
  return { data, error, reload: useCallback(() => setTick((t) => t + 1), []) }
}

export function useDebounced<T>(value: T, ms = 300) {
  const [out, setOut] = useState(value)
  useEffect(() => { const t = setTimeout(() => setOut(value), ms); return () => clearTimeout(t) }, [value, ms])
  return out
}

export const Ar = ({ children, className = '' }: { children: ReactNode; className?: string }) =>
  <span dir="auto" lang="ar" className={`block ${className}`}>{children || <span className="text-slate-300">—</span>}</span>

export const Page = ({ title, subtitle, actions, children }: {
  title: string; subtitle: string; actions?: ReactNode; children: ReactNode
}) => (
  <div className="mx-auto max-w-7xl space-y-5">
    <header className="flex flex-wrap items-end justify-between gap-3">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight text-slate-900">{title}</h1>
        <p className="text-sm text-slate-500">{subtitle}</p>
      </div>
      <div className="flex flex-wrap gap-2">{actions}</div>
    </header>
    {children}
  </div>
)

export const Loading = ({ error }: { error?: string }) => error
  ? <Notice tone="error">{error}</Notice>
  : <div className="flex justify-center p-10 text-slate-400"><Loader2 className="animate-spin" aria-label="Loading" /></div>

export const Notice = ({ tone = 'info', children }: { tone?: 'info' | 'error' | 'success' | 'warn'; children: ReactNode }) => {
  const colors = { info: 'border-indigo-200 bg-indigo-50 text-indigo-900', error: 'border-rose-200 bg-rose-50 text-rose-800',
    success: 'border-emerald-200 bg-emerald-50 text-emerald-800', warn: 'border-amber-200 bg-amber-50 text-amber-900' }
  return <div role={tone === 'error' ? 'alert' : 'status'} className={`rounded-lg border px-4 py-2.5 text-sm ${colors[tone]}`}>{children}</div>
}

const STATUS = {
  valid: ['Valid', 'bg-emerald-50 text-emerald-700', CheckCircle2],
  needs_review: ['Needs Review', 'bg-amber-50 text-amber-700', AlertTriangle],
  duplicate: ['Duplicate', 'bg-violet-50 text-violet-700', Copy],
  invalid: ['Invalid', 'bg-rose-50 text-rose-700', XCircle],
} as const

export function Status({ value }: { value: string }) {
  const [label, color, Icon] = STATUS[value as keyof typeof STATUS] ?? [value.replace('_', ' '), 'bg-slate-100 text-slate-600', null]
  return (
    <span className={`inline-flex items-center gap-1 whitespace-nowrap rounded-full px-2 py-0.5 text-xs font-medium capitalize ${color}`}>
      {Icon && <Icon size={12} />}{label}
    </span>
  )
}

export const Pager = ({ page, size, total, onChange }: { page: number; size: number; total: number; onChange: (p: number) => void }) => {
  const pages = Math.max(1, Math.ceil(total / size))
  return (
    <div className="flex items-center justify-between border-t border-slate-100 px-4 py-3 text-sm text-slate-500">
      <span>{total.toLocaleString()} result(s)</span>
      <span className="flex items-center gap-2">
        <button className="btn" disabled={page <= 1} onClick={() => onChange(page - 1)} aria-label="Previous page"><ChevronLeft size={16} /></button>
        Page {page} of {pages}
        <button className="btn" disabled={page >= pages} onClick={() => onChange(page + 1)} aria-label="Next page"><ChevronRight size={16} /></button>
      </span>
    </div>
  )
}

export const Modal = ({ title, onClose, children }: { title: string; onClose: () => void; children: ReactNode }) => {
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => e.key === 'Escape' && onClose()
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [onClose])
  return (
    <div className="fixed inset-0 z-30 flex items-center justify-center bg-slate-900/40 p-4">
      <div role="dialog" aria-modal="true" aria-label={title} className="card max-h-[90vh] w-full max-w-2xl overflow-y-auto p-5">
        <div className="mb-4 flex items-center justify-between">
          <h2 className="text-lg font-semibold">{title}</h2>
          <button className="btn" onClick={onClose} aria-label="Close"><X size={16} /></button>
        </div>
        {children}
      </div>
    </div>
  )
}

export function RecordForm({ initial, onSave, onCancel }: {
  initial?: Partial<RecordData>; onSave: (data: RecordData) => Promise<void>; onCancel: () => void
}) {
  const [data, setData] = useState<Record<string, string>>(() => Object.fromEntries(
    ['word', 'meaning', 'dialect', 'category', 'example', 'source'].map((k) => [k, (initial as any)?.[k] ?? ''])))
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  return (
    <form className="grid gap-3 sm:grid-cols-2" onSubmit={async (e) => {
      e.preventDefault()
      setBusy(true)
      try {
        await onSave(Object.fromEntries(Object.entries(data).map(([k, v]) => [k, v.trim() || null])) as RecordData)
      } catch (err) { setError((err as Error).message) } finally { setBusy(false) }
    }}>
      {Object.keys(data).map((key) => (
        <label key={key} className={`text-sm font-medium capitalize text-slate-600 ${['meaning', 'example'].includes(key) ? 'sm:col-span-2' : ''}`}>
          {key}{key === 'word' && ' *'}
          {['meaning', 'example'].includes(key)
            ? <textarea dir="auto" rows={2} className="input mt-1" value={data[key]} onChange={(e) => setData({ ...data, [key]: e.target.value })} />
            : <input dir="auto" className="input mt-1" required={key === 'word'} value={data[key]} onChange={(e) => setData({ ...data, [key]: e.target.value })} />}
        </label>
      ))}
      {error && <div className="sm:col-span-2"><Notice tone="error">{error}</Notice></div>}
      <div className="flex justify-end gap-2 sm:col-span-2">
        <button type="button" className="btn" onClick={onCancel}>Cancel</button>
        <button className="btn btn-primary" disabled={busy}>Save</button>
      </div>
    </form>
  )
}
