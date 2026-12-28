/** True in the public demo, where the browser answers these requests itself. See src/demo. */
export const DEMO = import.meta.env.VITE_DEMO === '1'
const TOKEN = 'influencer-desk-token'

export const token = {
  get: () => sessionStorage.getItem(TOKEN),
  set: (value: string) => sessionStorage.setItem(TOKEN, value),
  clear: () => sessionStorage.removeItem(TOKEN),
}

export class ApiError extends Error {
  constructor(message: string, readonly status: number) { super(message) }
}

type Params = Record<string, string | number | boolean | null | undefined>

function url(path: string, params?: Params) {
  const query = new URLSearchParams()
  for (const [k, v] of Object.entries(params ?? {})) if (v !== null && v !== undefined && v !== '') query.set(k, String(v))
  const text = query.toString()
  return `/api${path}${text ? `?${text}` : ''}`
}

function explain(detail: unknown): string {
  if (typeof detail === 'string') return detail
  if (Array.isArray(detail)) {
    return detail.map((d: { loc?: unknown[]; msg?: string }) =>
      `${String(d.loc?.at(-1) ?? '').replaceAll('_', ' ')}: ${(d.msg ?? '').replace(/^Value error, /, '')}`).join('. ')
  }
  return 'The request failed.'
}

async function request(method: string, path: string, options: { params?: Params; json?: unknown; form?: FormData } = {}): Promise<Response> {
  const headers: Record<string, string> = {}
  const saved = token.get()
  if (saved) headers.Authorization = `Bearer ${saved}`
  if (options.json !== undefined) headers['Content-Type'] = 'application/json'
  let response: Response
  try {
    response = DEMO ? await (await import('../demo/server')).handle(method, url(path, options.params), options) : await fetch(url(path, options.params), { method, headers, body: options.form ?? (options.json === undefined ? undefined : JSON.stringify(options.json)) })
  } catch {
    throw new ApiError('The server cannot be reached. Check that the API is running.', 0)
  }
  if (response.ok) return response
  if (response.status === 401 && path !== '/auth/login') {
    token.clear()
    window.dispatchEvent(new Event('signed-out'))
  }
  const body = await response.json().catch(() => null)
  throw new ApiError(explain(body?.detail), response.status)
}

const parse = async <T>(r: Promise<Response>): Promise<T> => {
  const response = await r
  return (response.status === 204 ? undefined : await response.json()) as T
}

export const api = {
  get: <T>(path: string, params?: Params) => parse<T>(request('GET', path, { params })),
  post: <T = unknown>(path: string, json: unknown = {}) => parse<T>(request('POST', path, { json })),
  patch: <T = unknown>(path: string, json: unknown) => parse<T>(request('PATCH', path, { json })),
  delete: (path: string) => parse<void>(request('DELETE', path)),
  upload: <T>(path: string, file: File, fields: Record<string, string> = {}) => {
    const form = new FormData()
    form.set('file', file)
    for (const [k, v] of Object.entries(fields)) form.set(k, v)
    return parse<T>(request('POST', path, { form }))
  },
  file: async (path: string, name: string, params?: Params) => new File([await (await request('GET', path, { params })).blob()], name),
  download: async (path: string, params?: Params) => {
    const response = await request('GET', path, { params })
    const name = /filename="([^"]+)"/.exec(response.headers.get('Content-Disposition') ?? '')?.[1] ?? 'export'
    const link = document.createElement('a')
    link.href = URL.createObjectURL(await response.blob())
    link.download = name
    link.click()
    setTimeout(() => URL.revokeObjectURL(link.href), 1000)
    return name
  },
}
