import type { AuthUser, LoginResponse } from "@/lib/api/contracts"

export interface LoginCredentials {
  organization_slug: string
  email: string
  password: string
}

export interface AuthApi {
  login(credentials: LoginCredentials): Promise<LoginResponse>
  me(signal?: AbortSignal): Promise<AuthUser>
  logout(): Promise<void>
}
