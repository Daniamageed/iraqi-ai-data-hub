import { useEffect, useState, type ComponentType } from 'react'
import { AudioLines, Bot, Database, FileText, LayoutDashboard, LogOut, Menu, PackageOpen, Search, Settings as Cog, ShieldCheck } from 'lucide-react'
import { api } from './api'
import { Loading, Notice } from './ui'
import Overview from './pages/Overview'
import Dataset from './pages/Dataset'
import Audio from './pages/Audio'
import Transcriptions from './pages/Transcriptions'
import Chatbot from './pages/Chatbot'
import Explorer from './pages/Explorer'
import Quality from './pages/Quality'
import Prep from './pages/Prep'
import Settings from './pages/Settings'

const PAGES: [string, string, ComponentType<{ admin: boolean }>, typeof Bot][] = [
  ['overview', 'Overview', Overview, LayoutDashboard],
  ['dataset', 'Dataset Management', Dataset, Database],
  ['audio', 'Audio Library', Audio, AudioLines],
  ['transcriptions', 'Transcriptions', Transcriptions, FileText],
  ['chatbot', 'AI Data Chatbot', Chatbot, Bot],
  ['explorer', 'Data Explorer', Explorer, Search],
  ['quality', 'Data Quality', Quality, ShieldCheck],
  ['preparation', 'Model Preparation', Prep, PackageOpen],
  ['settings', 'Settings', Settings, Cog],
]

type User = { username: string; role: string }

function SignIn({ onDone }: { onDone: (u: User) => void }) {
  const [status, setStatus] = useState<{ needs_setup: boolean; needs_setup_token: boolean }>()
  const [form, setForm] = useState({ username: '', password: '', setup_token: '' })
  const [error, setError] = useState('')
  useEffect(() => { api.get<typeof status>('/auth/status').then(setStatus, (e) => setError(`Cannot reach the API: ${e.message}`)) }, [])
  const setup = status?.needs_setup
  return (
    <div className="flex min-h-screen items-center justify-center p-4">
      <form className="card w-full max-w-sm space-y-4 p-7" onSubmit={async (e) => {
        e.preventDefault()
        try { onDone(await api.post<User>(setup ? '/auth/setup' : '/auth/login', form)) }
        catch (err) { setError((err as Error).message) }
      }}>
        <div>
          <h1 className="text-xl font-semibold text-indigo-700">Iraqi AI Data Hub</h1>
          <p className="text-sm text-slate-500">{setup ? 'Create the administrator account for this installation.' : 'Sign in to continue.'}</p>
        </div>
        <label className="block text-sm font-medium">Username
          <input className="input mt-1" autoComplete="username" required minLength={3} value={form.username} onChange={(e) => setForm({ ...form, username: e.target.value })} />
        </label>
        <label className="block text-sm font-medium">Password
          <input className="input mt-1" type="password" autoComplete={setup ? 'new-password' : 'current-password'} required minLength={10} value={form.password} onChange={(e) => setForm({ ...form, password: e.target.value })} />
          {setup && <span className="mt-1 block text-xs font-normal text-slate-500">At least 10 characters.</span>}
        </label>
        {status?.needs_setup_token && (
          <label className="block text-sm font-medium">Setup token
            <input className="input mt-1" required value={form.setup_token} onChange={(e) => setForm({ ...form, setup_token: e.target.value })} />
          </label>
        )}
        {error && <Notice tone="error">{error}</Notice>}
        <button className="btn btn-primary w-full" disabled={!status}>{setup ? 'Create account' : 'Sign in'}</button>
      </form>
    </div>
  )
}

export default function App() {
  const [user, setUser] = useState<User | null>()
  const [route, setRoute] = useState(location.hash.slice(2))
  const [open, setOpen] = useState(false)
  useEffect(() => {
    api.get<User>('/auth/me').then(setUser, () => setUser(null))
    const onHash = () => { setRoute(location.hash.slice(2)); setOpen(false) }
    const onOut = () => setUser(null)
    window.addEventListener('hashchange', onHash)
    window.addEventListener('signed-out', onOut)
    return () => { window.removeEventListener('hashchange', onHash); window.removeEventListener('signed-out', onOut) }
  }, [])
  if (user === undefined) return <Loading />
  if (!user) return <SignIn onDone={setUser} />
  const [key, title, Current] = PAGES.find((p) => p[0] === route) ?? PAGES[0]
  return (
    <div className="min-h-screen lg:flex">
      <div className="flex items-center gap-3 border-b border-slate-200 bg-white p-3 lg:hidden">
        <button className="btn" onClick={() => setOpen(!open)} aria-label="Menu"><Menu size={18} /></button>
        <strong>{title}</strong>
      </div>
      <aside className={`${open ? 'block' : 'hidden'} shrink-0 border-r border-slate-200 bg-white lg:sticky lg:top-0 lg:flex lg:h-screen lg:w-64 lg:flex-col`}>
        <div className="p-5">
          <div className="text-lg font-semibold text-indigo-700">Iraqi AI Data Hub</div>
          <p className="text-xs text-slate-500">Managing, transforming and exploring Iraqi Arabic datasets</p>
        </div>
        <nav className="flex-1 space-y-0.5 overflow-y-auto px-3">
          {PAGES.map(([id, label, , Icon]) => (
            <a key={id} href={`#/${id}`} aria-current={id === key ? 'page' : undefined}
              className={`flex items-center gap-3 rounded-lg px-3 py-2 text-sm font-medium ${id === key ? 'bg-indigo-50 text-indigo-700' : 'text-slate-600 hover:bg-slate-50'}`}>
              <Icon size={18} />{label}
            </a>
          ))}
        </nav>
        <div className="flex items-center justify-between border-t border-slate-100 p-4 text-sm">
          <span>{user.username} <span className="text-slate-400">· {user.role}</span></span>
          <button className="btn" aria-label="Sign out" onClick={() => api.post('/auth/logout').then(() => setUser(null))}><LogOut size={15} /></button>
        </div>
      </aside>
      <main className="min-w-0 flex-1 p-4 lg:p-8"><Current key={key} admin={user.role === 'admin'} /></main>
    </div>
  )
}
