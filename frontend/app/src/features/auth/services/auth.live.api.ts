import type { AuthApi } from "@/features/auth/services/auth.api"
import { apiClient } from "@/lib/api/client"
import { authUserSchema, loginResponseSchema } from "@/lib/api/contracts"
import { parseOrThrow } from "@/lib/api/parse-response"

export const authLiveApi: AuthApi = {
  async login({ organization_slug, email, password }) {
    const response = await apiClient.post("/auth/login", { organization_slug, email, password })
    return parseOrThrow(loginResponseSchema, response.data)
  },

  async me(signal) {
    const response = await apiClient.get("/auth/me", { signal })
    return parseOrThrow(authUserSchema, response.data)
  },

  async logout() {
    await apiClient.post("/auth/logout")
  },
}
