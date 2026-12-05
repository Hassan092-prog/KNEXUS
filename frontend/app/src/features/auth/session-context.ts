import { createContext } from "react"

import type { LoginCredentials } from "@/features/auth/services/auth.api"
import type { AuthUser } from "@/lib/api/contracts"

interface SessionContextValue {
  user: AuthUser | null
  login: (credentials: LoginCredentials) => Promise<void>
  logout: () => Promise<void>
}

export const SessionContext = createContext<SessionContextValue | null>(null)
