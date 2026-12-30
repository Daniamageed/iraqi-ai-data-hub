export class ApiError extends Error {
  constructor(public status: number, message: string) { super(message) }
}

const BASE = `${import.meta.env.VITE_API_BASE ?? ''}/api`
export const url = (path: string, params?: Record<string, unknown>) => {
  const query = new URLSearchParams()
  Object.entries(params ?? {}).forEach(([k, v]) => v !== undefined && v !== '' && v !== null && query.set(k, String(v)))
  return `${BASE}${path}${query.size ? `?${query}` : ''}`
}

async function request(path: string, init: RequestInit = {}) {
  const response = await fetch(path, {
    ...init,
    credentials: 'include',
    headers: { 'X-Requested-With': 'hub', ...init.headers },
  })
  if (!response.ok) {
    const body = await response.json().catch(() => null)
    const detail = Array.isArray(body?.detail)
      ? body.detail.map((e: { loc: string[]; msg: string }) => `${e.loc.at(-1)}: ${e.msg}`).join('; ')
      : body?.detail
    if (response.status === 401 && !path.includes('/auth/')) window.dispatchEvent(new Event('signed-out'))
    throw new ApiError(response.status, detail || `Request failed (${response.status})`)
  }
  return response
}

const json = async <T,>(path: string, init?: RequestInit): Promise<T> => {
  const response = await request(path, init)
  return response.status === 204 ? (undefined as T) : response.json()
}
const send = <T,>(method: string, path: string, body?: unknown) =>
  json<T>(url(path), {
    method,
    headers: body === undefined ? {} : { 'Content-Type': 'application/json' },
    body: body === undefined ? undefined : JSON.stringify(body),
  })

export const api = {
  get: <T,>(path: string, params?: Record<string, unknown>) => json<T>(url(path, params)),
  post: <T,>(path: string, body?: unknown) => send<T>('POST', path, body),
  put: <T,>(path: string, body: unknown) => send<T>('PUT', path, body),
  patch: <T,>(path: string, body: unknown) => send<T>('PATCH', path, body),
  del: (path: string) => send<void>('DELETE', path),
  upload: <T,>(path: string, file: File, fields: Record<string, string> = {}) => {
    const form = new FormData()
    form.append('file', file)
    Object.entries(fields).forEach(([k, v]) => form.append(k, v))
    return json<T>(url(path), { method: 'POST', body: form })
  },
  downloadPost: async (path: string, body: unknown, name: string) => {
    const response = await request(url(path), {
      method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body),
    })
    save(await response.blob(), name)
  },
}

export function save(blob: Blob, name: string) {
  const link = Object.assign(document.createElement('a'), { href: URL.createObjectURL(blob), download: name })
  link.click()
  URL.revokeObjectURL(link.href)
}

export type Rec = {
  id: string; word: string; meaning: string | null; dialect: string | null; category: string | null
  example: string | null; source: string | null; created_at: string; updated_at: string; score?: number
}
export type RecordData = Pick<Rec, 'word' | 'meaning' | 'dialect' | 'category' | 'example' | 'source'>
