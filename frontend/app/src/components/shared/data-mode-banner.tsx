import { FlaskConicalIcon } from "lucide-react"

import { getDataMode } from "@/lib/api"
import { cn } from "@/lib/utils"

/**
 * Discloses mock/demo data mode once, above routed content. Rendered only in
 * mock mode so live sessions keep a clean workspace; the sidebar footer also
 * reports the mode persistently.
 */
export function DataModeBanner({ className }: { className?: string }) {
  if (getDataMode() !== "mock") {
    return null
  }

  return (
    <div
      role="status"
      className={cn("mb-4 flex items-center gap-2 rounded-lg border border-border bg-muted/50 px-3 py-2 text-xs text-muted-foreground", className)}
    >
      <FlaskConicalIcon className="size-4 shrink-0" strokeWidth={1.5} aria-hidden="true" />
      <span className="shrink-0 font-medium text-foreground">Demo mode</span>
      <span className="min-w-0">
        Uses sample documents and responses
      </span>
    </div>
  )
}
