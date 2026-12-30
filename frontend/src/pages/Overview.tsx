import { Area, AreaChart, Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { AudioLines, BookOpen, Database, FileText, Newspaper, Plus, ShieldCheck, Tags } from 'lucide-react'
import { api, type Rec } from '../api'
import { Ar, Loading, Page, Status, useLoad } from '../ui'

type Slice = { name: string; value: number }
type Dashboard = {
  totals: Record<string, number>
  quality: { score: number; completeness: number; statuses: Record<string, number>; missing: Record<string, number> }
  categories: Slice[]; dialects: Slice[]; sources: Slice[]
  growth: { date: string; added: number; total: number }[]
  recent_activity: { id: string; word: string; action: string; at: string }[]
  recent_records: Rec[]
}
const INK = '#4f46e5'

const Bars = ({ title, data }: { title: string; data: Slice[] }) => (
  <section className="card p-4">
    <h2 className="mb-2 text-sm font-semibold">{title}</h2>
    <ResponsiveContainer width="100%" height={Math.max(140, data.length * 34)}>
      <BarChart data={data} layout="vertical" margin={{ right: 48 }}>
        <XAxis type="number" hide />
        <YAxis type="category" dataKey="name" width={150} tick={{ fontSize: 12 }} axisLine={false} tickLine={false}
          tickFormatter={(v: string) => (v.length > 22 ? `${v.slice(0, 21)}…` : v)} />
        <Tooltip cursor={{ fill: '#f1f5f9' }} />
        <Bar dataKey="value" name="Records" fill={INK} radius={[0, 4, 4, 0]} barSize={16}
          label={{ position: 'right', fontSize: 11, fill: '#475569' }} isAnimationActive={false} />
      </BarChart>
    </ResponsiveContainer>
  </section>
)

export default function Overview() {
  const { data, error } = useLoad(() => api.get<Dashboard>('/dashboard'), 'dashboard')
  if (!data) return <Loading error={error} />
  const t = data.totals
  const cards = [
    ['Dataset records', t.records, `${t.unique_words.toLocaleString()} unique headwords`, Database],
    ['Iraqi Arabic words', t.lexicon_tokens, `+ ${t.corpus_tokens.toLocaleString()} in the text corpus`, BookOpen],
    ['Audio recordings', t.audio, `${t.audio_hours} hours`, AudioLines],
    ['Transcriptions', t.transcriptions, `+ ${t.notes} topic notes`, FileText],
    ['Categories', t.categories, `${data.quality.missing.category.toLocaleString()} records uncategorised`, Tags],
    ['New records (7 days)', t.new_records_7d, 'by date added to the hub', Plus],
    ['Corpus documents', t.documents, 'articles and Q&A pairs', Newspaper],
    ['Data quality score', `${data.quality.score}%`, `${data.quality.completeness}% field completeness`, ShieldCheck],
  ] as const
  return (
    <Page title="Overview" subtitle="Every figure is calculated from the database.">
      <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
        {cards.map(([label, value, note, Icon]) => (
          <div key={label} className="card p-4">
            <div className="flex items-center justify-between text-sm text-slate-500">{label}<Icon size={16} className="text-indigo-500" /></div>
            <div className="mt-1 text-2xl font-semibold text-slate-900">{value.toLocaleString()}</div>
            <div className="text-xs text-slate-400">{note}</div>
          </div>
        ))}
      </div>
      <div className="grid gap-4 lg:grid-cols-2">
        <Bars title="Records by category" data={data.categories} />
        <Bars title="Records by dialect" data={data.dialects} />
        <Bars title="Records by source collection" data={data.sources} />
        <section className="card p-4">
          <h2 className="mb-2 text-sm font-semibold">Dataset growth</h2>
          <ResponsiveContainer width="100%" height={220}>
            <AreaChart data={data.growth.length === 1 ? [{ date: 'before', total: 0 }, ...data.growth] : data.growth}>
              <CartesianGrid stroke="#f1f5f9" vertical={false} />
              <XAxis dataKey="date" tick={{ fontSize: 11 }} />
              <YAxis tick={{ fontSize: 11 }} width={48} />
              <Tooltip />
              <Area dataKey="total" name="Total records" stroke={INK} strokeWidth={2} fill="#e0e7ff" isAnimationActive={false} />
            </AreaChart>
          </ResponsiveContainer>
        </section>
      </div>
      <div className="grid gap-4 lg:grid-cols-3">
        <section className="card p-4">
          <h2 className="mb-3 text-sm font-semibold">Quality overview</h2>
          <ul className="space-y-2">
            {Object.entries(data.quality.statuses).map(([k, v]) => (
              <li key={k} className="flex justify-between text-sm"><Status value={k} /><span>{v.toLocaleString()}</span></li>
            ))}
          </ul>
          <a className="mt-3 inline-block text-sm text-indigo-600" href="#/quality">Open quality report →</a>
        </section>
        <section className="card p-4">
          <h2 className="mb-3 text-sm font-semibold">Recent activity</h2>
          <ul className="space-y-2 text-sm">
            {data.recent_activity.map((a) => (
              <li key={a.id} className="flex justify-between gap-2"><Ar>{a.word}</Ar><span className="text-slate-400">{a.action} {new Date(a.at).toLocaleDateString()}</span></li>
            ))}
          </ul>
        </section>
        <section className="card p-4">
          <h2 className="mb-3 text-sm font-semibold">Recently added records</h2>
          <ul className="space-y-2 text-sm">
            {data.recent_records.map((r) => (
              <li key={r.id} className="grid grid-cols-2 gap-2"><Ar className="font-medium">{r.word}</Ar><Ar className="truncate text-slate-500">{r.meaning}</Ar></li>
            ))}
          </ul>
        </section>
      </div>
    </Page>
  )
}
