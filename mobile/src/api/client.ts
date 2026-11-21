function isLocalDevHost(url: string): boolean {
  return /^https?:\/\/(localhost|127\.0\.0\.1|10\.0\.2\.2|192\.168\.\d+\.\d+|10\.\d+\.\d+\.\d+)(:\d+)?(\/|$)/i.test(url)
}

function normalizeApiUrl(url: string): string {
  const cleaned = url.trim().replace(/\/$/, '')
  if (!cleaned) return ''
  if (cleaned.startsWith('https://') && isLocalDevHost(cleaned)) {
    return cleaned.replace(/^https:\/\//i, 'http://')
  }
  if (import.meta.env.PROD && cleaned.startsWith('http://') && !isLocalDevHost(cleaned)) {
    return cleaned.replace(/^http:\/\//i, 'https://')
  }
  return cleaned
}

export function getApiBase(): string {
  const custom = typeof localStorage !== 'undefined' ? localStorage.getItem('rombines.api_base') : null
  if (custom) {
    return normalizeApiUrl(custom)
  }
  const envBase = (import.meta.env.VITE_API_BASE_URL as string | undefined) ?? ''
  if (envBase) {
    return normalizeApiUrl(envBase)
  }
  // Native Capacitor WebView runs on http(s)://localhost without port 8000; default to USB-forwarded Django
  if (typeof window !== 'undefined' && window.location.hostname === 'localhost' && window.location.port !== '5173' && window.location.port !== '8000') {
    return 'http://127.0.0.1:8000'
  }
  return ''
}

export function setApiBase(url: string): void {
  if (typeof localStorage !== 'undefined') {
    const trimmed = url.trim().replace(/\/$/, '')
    if (!trimmed) {
      localStorage.removeItem('rombines.api_base')
    } else if (import.meta.env.PROD && !trimmed.startsWith('https://') && !isLocalDevHost(trimmed)) {
      throw new Error('Public API base URL must use HTTPS.')
    } else {
      localStorage.setItem('rombines.api_base', trimmed)
    }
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
