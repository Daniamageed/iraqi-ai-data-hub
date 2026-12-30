import { api, url } from '../api'
import { Loading, Page, useLoad } from '../ui'

type Info = { llm: { provider: string; model: string; configured: boolean }; search: { mode: string; error: string | null }; embedding_model: string; database: string; max_upload_mb: number }

export default function Settings() {
  const { data, error } = useLoad(() => api.get<Info>('/settings'), 'settings')
  if (!data) return <Loading error={error} />
  const rows = [
    ['AI provider', data.llm.provider], ['AI model', data.llm.model],
    ['API key', data.llm.configured ? 'Configured (never shown)' : 'Not configured'],
    ['Search mode', data.search.mode + (data.search.error ? ` — ${data.search.error}` : '')],
    ['Embedding model', data.embedding_model], ['Database', data.database], ['Max audio upload', `${data.max_upload_mb} MB`],
  ]
  return (
    <Page title="Settings" subtitle="Configuration is read from environment variables on the server.">
      <dl className="card divide-y divide-slate-100">
        {rows.map(([k, v]) => <div key={k} className="grid gap-1 p-4 text-sm sm:grid-cols-3"><dt className="text-slate-500">{k}</dt><dd className="font-medium sm:col-span-2">{v}</dd></div>)}
      </dl>
      <div className="card space-y-2 p-4 text-sm">
        <p><strong>Enable the AI chatbot:</strong> set <code>ANTHROPIC_API_KEY</code> (or <code>LLM_PROVIDER=openai</code> with <code>OPENAI_API_KEY</code> and <code>LLM_MODEL</code>) in <code>.env</code> and restart the API. Text you send in the chat then goes to that provider.</p>
        <p><strong>Enable semantic search:</strong> install <code>requirements-semantic.txt</code>, set <code>SEMANTIC_SEARCH=true</code> and restart.</p>
        <p><a className="text-indigo-600" href={url('/docs')} target="_blank" rel="noreferrer">API documentation →</a></p>
      </div>
    </Page>
  )
}
