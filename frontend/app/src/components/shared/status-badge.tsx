import { cn } from "@/lib/utils"
import { STATUS_LABELS } from "@/features/documents/document-labels"
import type { DocumentState } from "@/features/documents/types/document.types"

const statusDot: Record<DocumentState, string> = {
  queued: "bg-status-queued-foreground",
  processing: "bg-status-processing-foreground",
  complete: "bg-status-complete-foreground",
  failed: "bg-status-failed-foreground",
}

export function StatusBadge({
  status,
  className,
}: {
  status: DocumentState
  className?: string
}) {
  return (
    <span
      className={cn(
        "inline-flex items-center gap-2 text-xs font-medium whitespace-nowrap text-foreground",
        className,
      )}
    >
      <span
        aria-hidden="true"
        className={cn("size-1.5 shrink-0 rounded-full", statusDot[status])}
      />
      {STATUS_LABELS[status]}
    </span>
  )
}
