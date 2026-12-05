import { useCallback, useEffect, useRef, useState, type ReactNode } from "react"
import { useQueryClient } from "@tanstack/react-query"

import { ErrorState } from "@/components/shared/error-state"
import { LoadingIndicator } from "@/components/shared/loading-indicator"
import type { LoginCredentials } from "@/features/auth/services/auth.api"
import { SessionContext } from "@/features/auth/session-context"
import { getAuthApi } from "@/lib/api"
import { watchForUnauthorized } from "@/lib/api/client"
import { HTTP_STATUS, type AuthUser } from "@/lib/api/contracts"
import { toApiError } from "@/lib/api/error"

type SessionCheck = { status: "loading" | "ready" } | { status: "error"; error: unknown }

export function SessionProvider({ children }: { children: ReactNode }) {
  const queryClient = useQueryClient()
  const authApi = getAuthApi()
  const [user, setUser] = useState<AuthUser | null>(null)
  const [check, setCheck] = useState<SessionCheck>({ status: "loading" })
  const [checkAttempt, setCheckAttempt] = useState(0)
  const stopWatching = useRef<(() => void) | null>(null)

  const endSession = useCallback(() => {
    stopWatching.current?.()
    stopWatching.current = null
    queryClient.clear()
    setUser(null)
  }, [queryClient])

  const startSession = useCallback((authenticatedUser: AuthUser) => {
    stopWatching.current?.()
    stopWatching.current = watchForUnauthorized(endSession)
    setUser(authenticatedUser)
  }, [endSession])

  useEffect(() => {
    const controller = new AbortController()
    void authApi.me(controller.signal).then(
      (authenticatedUser) => {
        if (controller.signal.aborted) return
        startSession(authenticatedUser)
        setCheck({ status: "ready" })
      },
      (error: unknown) => {
        if (controller.signal.aborted) return
        setCheck(toApiError(error).status === HTTP_STATUS.UNAUTHORIZED
          ? { status: "ready" }
          : { status: "error", error })
      },
    )
    return () => {
      controller.abort()
      stopWatching.current?.()
    }
  }, [authApi, checkAttempt, startSession])

  async function login(credentials: LoginCredentials) {
    const response = await authApi.login(credentials)
    startSession(response.user)
  }

  async function logout() {
    const stopWatchingAtLogout = stopWatching.current
    await authApi.logout()
    if (stopWatching.current === stopWatchingAtLogout) endSession()
  }

  if (check.status !== "ready") {
    return (
      <main className="mx-auto grid min-h-screen max-w-lg place-items-center px-4">
        {check.status === "error" ? (
          <ErrorState
            error={check.error}
            onRetry={() => {
              setCheck({ status: "loading" })
              setCheckAttempt((attempt) => attempt + 1)
            }}
          />
        ) : <LoadingIndicator label="Checking your session" />}
      </main>
    )
  }

  return <SessionContext.Provider value={{ user, login, logout }}>{children}</SessionContext.Provider>
}
