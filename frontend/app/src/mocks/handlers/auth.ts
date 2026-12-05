import type { LoginCredentials } from "@/features/auth/services/auth.api"
import { apiErrorResponseSchema, authUserSchema, HTTP_STATUS, loginResponseSchema } from "@/lib/api/contracts"
import { MockApiError } from "@/lib/api/error"
import { mockDelay } from "@/lib/api/mode"
import invalidCredentials from "@/mocks/data/auth-invalid-credentials.json"
import loginResponse from "@/mocks/data/auth-login.json"
import logoutResponse from "@/mocks/data/auth-logout.json"
import meResponse from "@/mocks/data/auth-me.json"
import tooManyAttempts from "@/mocks/data/auth-too-many-attempts.json"
import unauthenticated from "@/mocks/data/auth-unauthenticated.json"

const FAILED_ATTEMPT_LIMIT = 5
const ATTEMPT_WINDOW_MS = 15 * 60 * 1000

export function createAuthHandlers() {
  const failuresByEmail = new Map<string, number[]>()
  let signedIn = false

  return {
    async login(credentials: LoginCredentials) {
      await mockDelay()
      const email = credentials.email.trim().toLowerCase()
      const now = Date.now()
      const failures = (failuresByEmail.get(email) ?? []).filter((time) => time > now - ATTEMPT_WINDOW_MS)
      if (failures.length >= FAILED_ATTEMPT_LIMIT) {
        throw new MockApiError(apiErrorResponseSchema.parse(tooManyAttempts), HTTP_STATUS.TOO_MANY_REQUESTS)
      }
      if (
        credentials.organization_slug.trim() !== "knexus-demo" ||
        email !== meResponse.email ||
        credentials.password !== "mock-password"
      ) {
        failuresByEmail.set(email, [...failures, now])
        throw new MockApiError(apiErrorResponseSchema.parse(invalidCredentials), HTTP_STATUS.UNAUTHORIZED)
      }

      failuresByEmail.delete(email)
      signedIn = true
      return loginResponseSchema.parse(loginResponse)
    },

    async me() {
      await mockDelay()
      if (!signedIn) {
        throw new MockApiError(apiErrorResponseSchema.parse(unauthenticated), HTTP_STATUS.UNAUTHORIZED)
      }
      return authUserSchema.parse(meResponse)
    },

    async logout() {
      await mockDelay()
      signedIn = false
      return logoutResponse
    },
  }
}
