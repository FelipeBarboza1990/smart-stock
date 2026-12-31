import { useQueryClient } from '@tanstack/react-query'
import { createContext, useCallback, useContext, useMemo, useSyncExternalStore, type ReactNode } from 'react'

import { api, clearSession, logoutReason, saveSession, sessionStore, type LogoutReason } from '../api/client'
import type { TokenPair, User } from '../api/types'

interface AuthValue {
  user: User | null
  isAdmin: boolean
  reason: LogoutReason | null
  login: (username: string, password: string) => Promise<User>
  logout: () => void
}

const AuthContext = createContext<AuthValue | null>(null)

export function AuthProvider({ children }: { children: ReactNode }) {
  const queryClient = useQueryClient()
  const session = useSyncExternalStore(sessionStore.subscribe, sessionStore.get)
  const reason = useSyncExternalStore(logoutReason.subscribe, logoutReason.get)

  const login = useCallback(async (username: string, password: string) => {
    const pair = await api<TokenPair>('/api/auth/login', {
      method: 'POST',
      body: { username: username.trim(), password },
      auth: false,
    })
    return saveSession(pair).user
  }, [])

  const logout = useCallback(() => {
    clearSession('logout')
    queryClient.clear()
  }, [queryClient])

  const value = useMemo<AuthValue>(
    () => ({
      user: session?.user ?? null,
      isAdmin: session?.user.role === 'admin',
      reason,
      login,
      logout,
    }),
    [session, reason, login, logout],
  )
  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>
}

// eslint-disable-next-line react-refresh/only-export-components
export function useAuth(): AuthValue {
  const ctx = useContext(AuthContext)
  if (!ctx) throw new Error('useAuth precisa estar dentro de <AuthProvider>')
  return ctx
}
