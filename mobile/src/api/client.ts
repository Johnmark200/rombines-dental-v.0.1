export function getApiBase(): string {
  const custom = typeof localStorage !== 'undefined' ? localStorage.getItem('rombines.api_base') : null
  if (custom) return custom.replace(/\/$/, '')
  const envBase = ((import.meta.env.VITE_API_BASE_URL as string | undefined) ?? '').replace(/\/$/, '')
  if (envBase) return envBase
  // Fallback for native Capacitor builds where origin is https://localhost
  if (typeof window !== 'undefined' && window.location.protocol === 'https:' && window.location.hostname === 'localhost') {
    return 'http://10.0.0.64:8000'
  }
  return ''
}

export function setApiBase(url: string): void {
  if (typeof localStorage !== 'undefined') {
    if (!url.trim()) localStorage.removeItem('rombines.api_base')
    else localStorage.setItem('rombines.api_base', url.trim().replace(/\/$/, ''))
  }
}

const TOKEN_KEY = 'rombines.token'

/**
 * Token storage abstraction. sessionStorage lives only for the tab/app session and is
 * never written to the service-worker cache. Native builds will swap this for secure storage.
 */
export const tokenStore = {
  get: () => sessionStorage.getItem(TOKEN_KEY),
  set: (t: string) => sessionStorage.setItem(TOKEN_KEY, t),
  clear: () => sessionStorage.removeItem(TOKEN_KEY),
}

export const AUTH_EXPIRED_EVENT = 'rombines:auth-expired'

export class ApiError extends Error {
  status: number
  code?: string
  fieldErrors?: Record<string, string>
  constructor(status: number, message: string, code?: string, fieldErrors?: Record<string, string>) {
    super(message)
    this.status = status
    this.code = code
    this.fieldErrors = fieldErrors
  }
}

interface Options {
  method?: 'GET' | 'POST'
  body?: unknown
  /** Login/register: a 401 means bad credentials, not an expired session. */
  public?: boolean
  signal?: AbortSignal
}

export async function api<T>(path: string, opts: Options = {}): Promise<T> {
  const headers: Record<string, string> = { Accept: 'application/json' }
  const token = tokenStore.get()
  if (token && !opts.public) headers.Authorization = `Bearer ${token}`
  if (opts.body !== undefined) headers['Content-Type'] = 'application/json'

  const base = getApiBase()
  let res: Response
  try {
    res = await fetch(`${base}${path}`, {
      method: opts.method ?? (opts.body !== undefined ? 'POST' : 'GET'),
      headers,
      body: opts.body !== undefined ? JSON.stringify(opts.body) : undefined,
      signal: opts.signal,
      credentials: 'omit', // bearer token only; never send cookies
    })
  } catch (e) {
    if ((e as Error).name === 'AbortError') throw e
    throw new ApiError(0, `Cannot reach clinic server at ${base || '(same-origin)'}. Check your Wi-Fi or server address.`, 'network')
  }

  // Django sometimes answers with plain text (e.g. 403 HttpResponseForbidden) instead of JSON.
  const isJson = res.headers.get('content-type')?.includes('application/json')
  const payload = isJson ? await res.json().catch(() => null) : await res.text().catch(() => '')

  if (res.ok) return payload as T

  if (res.status === 401 && !opts.public) {
    tokenStore.clear()
    window.dispatchEvent(new Event(AUTH_EXPIRED_EVENT))
  }
  const obj = (isJson && payload && typeof payload === 'object' ? payload : {}) as {
    message?: string
    code?: string
    errors?: Record<string, string>
  }
  const fallback =
    typeof payload === 'string' && payload.length > 0 && payload.length < 200
      ? payload
      : res.status === 403
        ? 'You do not have permission to do that.'
        : res.status === 404
          ? 'That item could not be found.'
          : res.status >= 500
            ? 'The clinic server had a problem. Please try again.'
            : 'The request could not be completed.'
  throw new ApiError(res.status, obj.message ?? fallback, obj.code, obj.errors)
}
