import { useState } from "react"
import { Outlet, useMatch } from "react-router-dom"

import { AppHeader } from "@/components/layout/app-header"
import { AppSidebar } from "@/components/layout/app-sidebar"
import { PageContainer } from "@/components/shared/page-container"
import { DataModeBanner } from "@/components/shared/data-mode-banner"
import { cn } from "@/lib/utils"

/**
 * Application shell: fixed sidebar (lg+), Sheet drawer (below lg),
 * sticky header, and the main scroll container for routed pages.
 * Consistent across every route.
 */
export function RootLayout() {
  const [mobileNavOpen, setMobileNavOpen] = useState(false)
  const isAssistant = Boolean(useMatch("/assistant"))

  return (
    <div className={cn("flex min-h-screen bg-background", isAssistant && "h-dvh min-h-0 overflow-hidden")}>
      <a
        href="#main-content"
        className="sr-only rounded-md bg-primary px-3 py-2 text-sm text-primary-foreground focus:not-sr-only focus:fixed focus:top-2 focus:left-2 focus:z-50"
      >
        Skip to content
      </a>

      <AppSidebar
        mobileOpen={mobileNavOpen}
        onMobileOpenChange={setMobileNavOpen}
      />

      <div className="flex min-w-0 flex-1 flex-col lg:pl-[248px]">
        <AppHeader onNavOpen={() => setMobileNavOpen(true)} />
        <main id="main-content" className={cn("flex-1", isAssistant && "flex min-h-0 min-w-0 flex-col")}>
          {isAssistant ? (
            <Outlet />
          ) : (
            <PageContainer>
              <DataModeBanner />
              <Outlet />
            </PageContainer>
          )}
        </main>
      </div>
    </div>
  )
}
