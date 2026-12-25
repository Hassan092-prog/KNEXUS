import { useState } from "react"
import { ArrowUpIcon, Loader2Icon } from "lucide-react"

import { Button } from "@/components/ui/button"
import { Textarea } from "@/components/ui/textarea"
import { cn } from "@/lib/utils"

const DEFAULT_MAX_LENGTH = 4000

export function QueryComposer({
  onSubmit,
  pending = false,
  placeholder = "Ask about your documents",
  maxLength = DEFAULT_MAX_LENGTH,
  className,
  ariaLabel = "Question for the knowledge assistant",
}: {
  onSubmit: (question: string) => void
  pending?: boolean
  placeholder?: string
  maxLength?: number
  className?: string
  ariaLabel?: string
}) {
  const [value, setValue] = useState("")
  const trimmed = value.trim()
  const overLimit = trimmed.length > maxLength
  const canSubmit = !pending && !overLimit && trimmed.length > 0

  function submitQuestion() {
    if (!canSubmit) return
    onSubmit(trimmed)
    setValue("")
  }

  return (
    <form
      aria-label="Ask a question"
      className={cn("flex flex-col gap-2", className)}
      onSubmit={(event) => {
        event.preventDefault()
        submitQuestion()
      }}
    >
      <div className="rounded-2xl border border-input bg-card p-2 transition-colors has-[textarea:focus-visible]:border-ring has-[textarea:focus-visible]:ring-2 has-[textarea:focus-visible]:ring-ring/30">
        <Textarea
          aria-label={ariaLabel}
          value={value}
          maxLength={maxLength + Math.floor(maxLength / 10)}
          onChange={(event) => setValue(event.target.value)}
          onKeyDown={(event) => {
            if (event.key === "Enter" && !event.shiftKey && !event.nativeEvent.isComposing) {
              event.preventDefault()
              submitQuestion()
            }
          }}
          placeholder={placeholder}
          rows={1}
          enterKeyHint="send"
          className="min-h-10 max-h-[min(10rem,30dvh)] resize-none rounded-lg border-0 px-2 py-2 focus-visible:ring-0 dark:bg-transparent"
          aria-invalid={overLimit}
        />
        <div className="flex items-center justify-end gap-3 px-1">
          <p className="sr-only text-xs text-muted-foreground sm:not-sr-only sm:mr-auto">
            Enter to send · Shift+Enter for a new line
          </p>
          {trimmed.length > 0 ? (
            <span className={cn("text-xs tabular-nums", overLimit ? "text-destructive" : "text-muted-foreground")}>
              {trimmed.length.toLocaleString()}/{maxLength.toLocaleString()}
            </span>
          ) : null}
          <Button type="submit" disabled={!canSubmit} aria-label="Submit question" size="lg">
            {pending ? (
              <Loader2Icon className="size-4 motion-safe:animate-spin" aria-hidden="true" />
            ) : (
              <ArrowUpIcon className="size-4" strokeWidth={1.5} aria-hidden="true" />
            )}
            Ask
          </Button>
        </div>
      </div>

      {overLimit ? (
        <p role="alert" className="px-1 text-xs font-medium text-destructive">
          The question exceeds the maximum of {maxLength.toLocaleString()} characters after trimming
        </p>
      ) : null}
    </form>
  )
}
