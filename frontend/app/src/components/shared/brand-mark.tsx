import { cn } from "@/lib/utils"

export function BrandMark({ className }: { className?: string }) {
  return (
    <img
      src={`${import.meta.env.BASE_URL}favicon.svg`}
      alt=""
      width={32}
      height={32}
      className={cn("size-8 shrink-0", className)}
    />
  )
}
