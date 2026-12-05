import { useContext } from "react"
import { Navigate, Outlet } from "react-router-dom"

import { SessionContext } from "@/features/auth/session-context"

export function RequireSession() {
  const session = useContext(SessionContext)
  return session?.user ? <Outlet /> : <Navigate to="/login" replace />
}
