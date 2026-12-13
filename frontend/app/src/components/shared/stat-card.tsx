import { cn } from "@/lib/utils"

/**
 * Metric card: prominent value with label, optional icon and caption.
 * Surface, border, and padding are consistent across all instances.
 * Labels use sentence case at a readable size; the numeric value is the
 * strongest visual element on the card.
 */
export function StatCard({
  value,
  label,
  caption,
  icon,
  className,
}: {
  value: React.ReactNode
  label: string
  caption?: string
  icon?: React.ReactNode
  className?: string
}) {
  return (
    <div
      className={cn(
        "flex h-full flex-col rounded-xl border border-border bg-card p-4 xl:p-5",
        className,
      )}
    >
      <div className="flex items-start justify-between gap-2">
        <p className="text-xs font-medium text-muted-foreground">
          {label}
        </p>
        {icon ? <span className="text-muted-foreground">{icon}</span> : null}
      </div>
      <div className="mt-2 text-3xl leading-none font-medium tabular-nums text-foreground">
        {value}
      </div>
      {caption ? (
        <p className="mt-1 text-xs text-muted-foreground leading-relaxed">{caption}</p>
      ) : null}
    </div>
  )
}
