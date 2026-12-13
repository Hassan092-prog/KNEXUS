import { useContext, useState, type FormEvent } from "react"
import { Navigate } from "react-router-dom"

import { BrandMark } from "@/components/shared/brand-mark"
import { Button } from "@/components/ui/button"
import { Card, CardContent, CardHeader } from "@/components/ui/card"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import { SessionContext } from "@/features/auth/session-context"
import { HTTP_STATUS } from "@/lib/api/contracts"
import { toApiError } from "@/lib/api/error"

function loginErrorMessage(error: unknown): string {
  const { code, status, detail } = toApiError(error)
  if (code === "INVALID_CREDENTIALS" || status === HTTP_STATUS.UNAUTHORIZED) {
    return "Invalid organization, email or password"
  }
  if (code === "TOO_MANY_ATTEMPTS" || status === HTTP_STATUS.TOO_MANY_REQUESTS) {
    return "Too many attempts, try again later"
  }
  return detail
}

export function LoginPage() {
  const session = useContext(SessionContext)
  const [submitting, setSubmitting] = useState(false)
  const [error, setError] = useState("")

  if (!session || session.user) return <Navigate to="/" replace />
  const { login } = session

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (submitting) return
    const data = new FormData(event.currentTarget)

    setSubmitting(true)
    setError("")
    try {
      await login({
        organization_slug: String(data.get("organization_slug")).trim(),
        email: String(data.get("email")).trim(),
        password: String(data.get("password")),
      })
    } catch (error) {
      setError(loginErrorMessage(error))
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <main className="flex min-h-screen items-center justify-center bg-background px-4 py-8">
      <Card className="w-full max-w-sm">
        <CardHeader className="flex items-center gap-3">
          <BrandMark className="size-9" />
          <h1 className="text-xl font-semibold tracking-tight">Sign in to KNEXUS</h1>
        </CardHeader>
        <CardContent>
          <form onSubmit={handleSubmit} className="space-y-4">
            <div className="space-y-2">
              <Label htmlFor="login-organization">Organization</Label>
              <Input
                id="login-organization"
                name="organization_slug"
                defaultValue="knexus-demo"
                maxLength={100}
                required
              />
            </div>
            <div className="space-y-2">
              <Label htmlFor="login-email">Email</Label>
              <Input id="login-email" name="email" type="email" autoComplete="username" maxLength={320} required />
            </div>
            <div className="space-y-2">
              <Label htmlFor="login-password">Password</Label>
              <Input
                id="login-password"
                name="password"
                type="password"
                autoComplete="current-password"
                maxLength={1024}
                required
              />
            </div>
            {error ? <p role="alert" className="text-sm text-destructive">{error}</p> : null}
            <Button type="submit" className="w-full" disabled={submitting}>
              {submitting ? "Signing in…" : "Sign in"}
            </Button>
          </form>
        </CardContent>
      </Card>
    </main>
  )
}
