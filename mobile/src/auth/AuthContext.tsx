import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from 'react'
import { api, AUTH_EXPIRED_EVENT, tokenStore } from '../api/client'
import type { TokenResponse, User } from '../api/types'

interface AuthState {
  user: User | null
  loading: boolean
  login: (identifier: string, password: string) => Promise<User>
  register: (payload: Record<string, unknown>) => Promise<void>
  logout: () => Promise<void>
}

const Ctx = createContext<AuthState | null>(null)

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<User | null>(null)
  const [loading, setLoading] = useState<boolean>(!!tokenStore.get())

  // Restore session: the server is the source of truth, so always validate the stored token.
  useEffect(() => {
    if (!tokenStore.get()) return
    api<{ user: User }>('/api/v1/auth/me/')
      .then((r) => setUser(r.user))
      .catch(() => tokenStore.clear())
      .finally(() => setLoading(false))
  }, [])

  useEffect(() => {
    const onExpired = () => setUser(null)
    window.addEventListener(AUTH_EXPIRED_EVENT, onExpired)
    return () => window.removeEventListener(AUTH_EXPIRED_EVENT, onExpired)
  }, [])

  const accept = (r: TokenResponse) => {
    tokenStore.set(r.token)
    setUser(r.user)
  }

  const login = useCallback(async (identifier: string, password: string) => {
    const res = await api<TokenResponse>('/api/v1/auth/token/', { body: { identifier, password }, public: true })
    accept(res)
    return res.user
  }, [])

  const register = useCallback(async (payload: Record<string, unknown>) => {
    accept(await api<TokenResponse>('/api/v1/auth/register/', { body: payload, public: true }))
  }, [])

  const logout = useCallback(async () => {
    try {
      await api('/api/v1/auth/logout/', { method: 'POST', body: {} })
    } catch {
      /* server unreachable or token already invalid: still sign out locally */
    }
    tokenStore.clear()
    setUser(null)
  }, [])

  const value = useMemo(() => ({ user, loading, login, register, logout }), [user, loading, login, register, logout])
  return <Ctx.Provider value={value}>{children}</Ctx.Provider>
}

export function useAuth() {
  const c = useContext(Ctx)
  if (!c) throw new Error('useAuth must be used inside AuthProvider')
  return c
}
