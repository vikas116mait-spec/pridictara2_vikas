import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from 'react'
import { ApiError, get, post, setUnauthorizedHandler, tokenStore } from './api'
import type { User } from './types'

interface AuthState {
  user: User | null
  loading: boolean
  login: (email: string, password: string) => Promise<User>
  demoLogin: (role: string) => Promise<User>
  register: (data: { email: string; password: string; full_name: string; grade_level: number; school_code?: string }) => Promise<User>
  logout: () => void
  refresh: () => Promise<void>
}

const AuthContext = createContext<AuthState | null>(null)

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<User | null>(null)
  const [loading, setLoading] = useState(true)

  const logout = useCallback(() => {
    tokenStore.clear()
    setUser(null)
  }, [])

  const refresh = useCallback(async () => {
    if (!tokenStore.get()) {
      setUser(null)
      return
    }
    // Only a rejected token signs the user out. A server restart or a network blip is retried instead,
    // so a reload at a bad moment does not throw away the session.
    for (let attempt = 0; ; attempt++) {
      try {
        setUser(await get<User>('/auth/me'))
        return
      } catch (e) {
        if (e instanceof ApiError && e.status === 401) return logout()
        if (attempt >= 4) return setUser(null)
        await new Promise((r) => setTimeout(r, 1000 * (attempt + 1)))
      }
    }
  }, [logout])

  useEffect(() => {
    setUnauthorizedHandler(logout)
    refresh().finally(() => setLoading(false))
    // Signing in or out in another tab: follow it, so this tab never shows one user with another's token.
    const onStorage = (e: StorageEvent) => {
      if (e.key === 'predictara-token' || e.key === null) window.location.reload()
    }
    window.addEventListener('storage', onStorage)
    return () => window.removeEventListener('storage', onStorage)
  }, [refresh, logout])

  const login = useCallback(async (email: string, password: string) => {
    const u = await post<User>('/auth/login', { email, password })
    if (u.token) tokenStore.set(u.token)
    setUser(u)
    return u
  }, [])

  const demoLogin = useCallback(async (role: string) => {
    const u = await post<User>('/auth/demo-login', { role })
    if (u.token) tokenStore.set(u.token)
    setUser(u)
    return u
  }, [])

  const register = useCallback(async (data: Parameters<AuthState['register']>[0]) => {
    const u = await post<User>('/auth/register', data)
    if (u.token) tokenStore.set(u.token)
    setUser(u)
    return u
  }, [])

  const value = useMemo(() => ({ user, loading, login, demoLogin, register, logout, refresh }), [user, loading, login, demoLogin, register, logout, refresh])
  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>
}

// eslint-disable-next-line react-refresh/only-export-components
export function useAuth() {
  const ctx = useContext(AuthContext)
  if (!ctx) throw new Error('useAuth must be used inside AuthProvider')
  return ctx
}

export const HOME_BY_ROLE: Record<string, string> = {
  STUDENT: '/student',
  PARENT: '/parent',
  TEACHER: '/teacher',
  ADMIN: '/admin',
}
