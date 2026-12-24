import { useContext, useState } from "react"
import { Link, useLocation } from "react-router-dom"
import { MenuIcon } from "lucide-react"

import { Button } from "@/components/ui/button"
import { Badge } from "@/components/ui/badge"
import {
  Breadcrumb,
  BreadcrumbItem,
  BreadcrumbLink,
  BreadcrumbList,
  BreadcrumbPage,
  BreadcrumbSeparator,
} from "@/components/ui/breadcrumb"
import { resolveBreadcrumbs } from "@/components/layout/nav-config"
import { BrandMark } from "@/components/shared/brand-mark"
import { ThemeToggle } from "@/components/shared/theme-toggle"
import { SessionContext } from "@/features/auth/session-context"
import { ROLE_LABELS } from "@/features/documents/document-labels"
import { toApiError } from "@/lib/api/error"

/**
 * Header with breadcrumbs, navigation, theme control and session controls.
 */
export function AppHeader({
  onNavOpen,
}: {
  onNavOpen: () => void
}) {
  const { pathname } = useLocation()
  const breadcrumbs = resolveBreadcrumbs(pathname)
  const session = useContext(SessionContext)
  const [loggingOut, setLoggingOut] = useState(false)
  const [logoutError, setLogoutError] = useState("")

  async function handleLogout() {
    if (!session || loggingOut) return
    setLoggingOut(true)
    setLogoutError("")
    try {
      await session.logout()
    } catch (error) {
      setLogoutError(toApiError(error).detail)
    } finally {
      setLoggingOut(false)
    }
  }

  return (
    <header className="sticky top-0 z-20 flex h-14 shrink-0 items-center gap-2 border-b border-border bg-background px-4 sm:px-4 lg:px-6">
      <Button
        variant="ghost"
        size="icon"
        onClick={onNavOpen}
        className="lg:hidden"
        aria-label="Open navigation menu"
      >
        <MenuIcon className="size-4" aria-hidden="true" />
      </Button>

      <Link
        to="/"
        aria-label="KNEXUS home"
        className="shrink-0 rounded-md outline-none focus-visible:ring-2 focus-visible:ring-ring lg:hidden"
      >
        <BrandMark className="size-6" />
      </Link>

      <Breadcrumb className={session?.user ? "hidden sm:block" : undefined}>
        <BreadcrumbList>
          {breadcrumbs.map((crumb, index) => {
            const isLast = index === breadcrumbs.length - 1
            return (
              <BreadcrumbItem key={`${crumb.label}-${index}`}>
                {isLast || !crumb.href ? (
                  <BreadcrumbPage className="text-xs font-medium text-muted-foreground">
                    {crumb.label}
                  </BreadcrumbPage>
                ) : (
                  <BreadcrumbLink asChild>
                    <Link
                      to={crumb.href}
                      className="text-xs font-medium text-muted-foreground hover:text-foreground transition-colors"
                    >
                      {crumb.label}
                    </Link>
                  </BreadcrumbLink>
                )}
                {!isLast ? (
                  <BreadcrumbSeparator className="size-4 text-muted-foreground" />
                ) : null}
              </BreadcrumbItem>
            )
          })}
        </BreadcrumbList>
      </Breadcrumb>

      <div className="ml-auto flex min-w-0 items-center gap-2">
        {session?.user ? (
          <>
            <span className="truncate text-sm font-medium" title={session.user.full_name}>
              {session.user.full_name}
            </span>
            <Badge variant="secondary" className="shrink-0">{ROLE_LABELS[session.user.role]}</Badge>
            <Button variant="outline" size="sm" className="shrink-0" disabled={loggingOut} onClick={handleLogout}>
              {loggingOut ? "Logging out…" : "Logout"}
            </Button>
          </>
        ) : null}
        <ThemeToggle />
      </div>
      {logoutError ? (
        <p role="alert" className="absolute top-full right-3 left-3 mt-1 rounded-md border bg-background p-2 text-sm text-destructive sm:left-auto sm:max-w-sm">
          {logoutError}
        </p>
      ) : null}
    </header>
  )
}
