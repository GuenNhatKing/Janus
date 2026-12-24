import { useQueryClient } from '@tanstack/react-query'
import { createContext, useCallback, useContext, useEffect, useState, type ReactNode } from 'react'
import { registerSessionExpiredHandler, tokenStorage } from '@/lib/api-client'
import { authApi } from './api'
import type { LoginPayload, RegisterPayload, UserResponse } from './types'

export const authKeys = {
  me: ['auth', 'me'] as const,
}

export interface AuthContextValue {
  user: UserResponse | null
  isAuthenticated: boolean
  isLoading: boolean
  login: (payload: LoginPayload) => Promise<UserResponse>
  register: (payload: RegisterPayload) => Promise<UserResponse>
  logout: () => Promise<void>
  refreshMe: () => Promise<UserResponse | null>
  setUser: (user: UserResponse | null) => void
}

const AuthContext = createContext<AuthContextValue | null>(null)

export function AuthProvider({ children }: { children: ReactNode }) {
  const queryClient = useQueryClient()
  const [user, setUser] = useState<UserResponse | null>(null)
  const [isLoading, setIsLoading] = useState<boolean>(() => Boolean(tokenStorage.getAccessToken()))

  const clearSession = useCallback(() => {
    tokenStorage.clear()
    void queryClient.cancelQueries()
    setUser(null)
    queryClient.clear()
  }, [queryClient])

  const refreshMe = useCallback(async (): Promise<UserResponse | null> => {
    if (!tokenStorage.getAccessToken()) {
      setUser(null)
      setIsLoading(false)
      return null
    }
    try {
      const me = await authApi.getMe()
      setUser(me)
      return me
    } catch {
      clearSession()
      return null
    } finally {
      setIsLoading(false)
    }
  }, [clearSession])

  useEffect(() => {
    const unsubscribe = registerSessionExpiredHandler(() => {
      setUser(null)
      queryClient.clear()
    })

    if (!tokenStorage.getAccessToken()) {
      return unsubscribe
    }

    let cancelled = false
    authApi
      .getMe()
      .then((me) => {
        if (!cancelled) setUser(me)
      })
      .catch(() => {
        if (!cancelled) clearSession()
      })
      .finally(() => {
        if (!cancelled) setIsLoading(false)
      })

    return () => {
      cancelled = true
      unsubscribe()
    }
  }, [queryClient, clearSession])

  const login = useCallback(
    async (payload: LoginPayload): Promise<UserResponse> => {
      const tokens = await authApi.login(payload)
      tokenStorage.setTokens(tokens)
      const me = await authApi.getMe()
      setUser(me)
      await queryClient.invalidateQueries()
      return me
    },
    [queryClient],
  )

  const register = useCallback(async (payload: RegisterPayload): Promise<UserResponse> => {
    return authApi.register(payload)
  }, [])

  const logout = useCallback(async (): Promise<void> => {
    try {
      if (tokenStorage.getAccessToken()) {
        await authApi.logout()
      }
    } catch {
      // Clear local session regardless of remote revocation status.
    } finally {
      clearSession()
    }
  }, [clearSession])

  return (
    <AuthContext.Provider
      value={{
        user,
        isAuthenticated: Boolean(user),
        isLoading,
        login,
        register,
        logout,
        refreshMe,
        setUser,
      }}
    >
      {children}
    </AuthContext.Provider>
  )
}

export function useAuth(): AuthContextValue {
  const ctx = useContext(AuthContext)
  if (!ctx) throw new Error('useAuth must be used within AuthProvider')
  return ctx
}
