import { useCallback, useEffect, useLayoutEffect, useRef, useState, type UIEvent } from "react"
import { ArrowDownIcon, Loader2Icon } from "lucide-react"

import { Button } from "@/components/ui/button"
import { BrandMark } from "@/components/shared/brand-mark"
import { DataModeBanner } from "@/components/shared/data-mode-banner"
import { ErrorState } from "@/components/shared/error-state"
import { QueryComposer } from "@/features/assistant/components/query-composer"
import { MessageBubble } from "@/features/assistant/components/message-bubble"
import { CitationCard } from "@/features/assistant/components/citation-card"
import { AbstentionCard } from "@/features/assistant/components/abstention-card"
import { getAssistantApi } from "@/lib/api"
import { ApiError, toApiError } from "@/lib/api/error"
import { cn } from "@/lib/utils"
import type { QueryResponse } from "@/features/assistant/types/assistant.types"

const chatRail = "mx-auto w-full max-w-3xl px-4 sm:px-6"
const NEAR_BOTTOM_PX = 48

type QuestionStatus = "pending" | "answered" | "abstained" | "failed"

interface QuestionEntry {
  id: string
  question: string
  status: QuestionStatus
  response?: QueryResponse
  /** Normalized failure for provider/network/validation outcomes. */
  error?: ApiError
}

export function AssistantPage() {
  const [entries, setEntries] = useState<QuestionEntry[]>([])
  const [pending, setPending] = useState(false)
  const [showLatest, setShowLatest] = useState(false)
  const historyRef = useRef<HTMLDivElement>(null)
  const messagesRef = useRef<HTMLDivElement>(null)
  const followsLatest = useRef(true)

  const hasConversation = entries.length > 0

  function submitQuestion(question: string) {
    if (pending) return
    followsLatest.current = true
    const entryId = createEntryId()
    setEntries((current) => [...current, { id: entryId, question, status: "pending" }])
    setPending(true)

    void getAssistantApi()
      .submitQuery({ question, top_k: 5, stream: false })
      .then((response) => {
        setEntries((current) =>
          current.map((entry) =>
            entry.id === entryId
              ? { ...entry, status: response.abstained ? "abstained" : "answered", response }
              : entry,
          ),
        )
      })
      .catch((error: unknown) => {
        const normalized = new ApiError(toApiError(error))
        setEntries((current) =>
          current.map((entry) =>
            entry.id === entryId
              ? { ...entry, status: "failed", error: normalized }
              : entry,
          ),
        )
      })
      .finally(() => {
        setPending(false)
      })
  }

  const scrollToLatest = useCallback(() => {
    followsLatest.current = true
    const history = historyRef.current
    if (history) history.scrollTop = history.scrollHeight
    setShowLatest(false)
  }, [])

  function handleHistoryScroll({ currentTarget }: UIEvent<HTMLDivElement>) {
    const distanceFromBottom = currentTarget.scrollHeight - currentTarget.clientHeight - currentTarget.scrollTop
    followsLatest.current = distanceFromBottom <= NEAR_BOTTOM_PX
    setShowLatest(!followsLatest.current)
  }

  useLayoutEffect(() => {
    if (followsLatest.current && entries.length > 0) scrollToLatest()
  }, [entries, scrollToLatest])

  useEffect(() => {
    const history = historyRef.current
    const messages = messagesRef.current
    if (!hasConversation || !history || !messages) return

    const observer = new ResizeObserver(() => {
      if (followsLatest.current) scrollToLatest()
    })
    observer.observe(history)
    observer.observe(messages)
    return () => observer.disconnect()
  }, [hasConversation, scrollToLatest])

  return (
    <section
      aria-label="Assistant conversation"
      className={cn("flex min-h-0 flex-1 flex-col", !hasConversation && "overflow-y-auto")}
    >
      <div className={cn(chatRail, "shrink-0 pt-3")}>
        <DataModeBanner className="mb-0" />
      </div>

      {hasConversation ? (
        <div
          ref={historyRef}
          role="log"
          aria-label="Chat history"
          tabIndex={0}
          onScroll={handleHistoryScroll}
          className="relative min-h-0 flex-1 overflow-y-auto overscroll-contain focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-ring"
        >
          <div ref={messagesRef} className={cn(chatRail, "space-y-8 pt-6 pb-8 sm:pt-8")}>
            {entries.map((entry) => <AssistantEntryCard key={entry.id} entry={entry} />)}
          </div>
        </div>
      ) : null}

      <div
        className={cn(
          "shrink-0 bg-background pb-[max(0.75rem,env(safe-area-inset-bottom))]",
          hasConversation ? "pt-2" : "my-auto pt-8 pb-8",
        )}
      >
        <div className={chatRail}>
          {hasConversation ? <h1 className="sr-only">Assistant</h1> : (
            <div className="mb-6 flex flex-col items-center gap-3 text-center sm:mb-8">
              <BrandMark className="size-11" />
              <h1 className="text-2xl font-medium text-foreground sm:text-3xl">
                Ask your knowledge base
              </h1>
              <p className="max-w-md text-sm leading-relaxed text-muted-foreground">
                Get answers from your organization’s documents, with excerpts you can check
              </p>
            </div>
          )}

          <div className="relative">
            {showLatest ? (
              <Button
                type="button"
                variant="outline"
                size="sm"
                className="absolute bottom-full left-1/2 z-10 mb-3 -translate-x-1/2 bg-card shadow-sm"
                onClick={() => {
                  scrollToLatest()
                  historyRef.current?.focus({ preventScroll: true })
                }}
              >
                <ArrowDownIcon className="size-4" aria-hidden="true" />
                Jump to latest
              </Button>
            ) : null}
            <QueryComposer onSubmit={submitQuestion} pending={pending} />
          </div>
          <p className="mt-2 text-center text-xs leading-relaxed text-muted-foreground">
            Each question is answered independently using documents the assistant can access
          </p>
        </div>
      </div>
    </section>
  )
}

function AssistantEntryCard({ entry }: { entry: QuestionEntry }) {
  return (
    <div className="flex min-w-0 flex-col gap-4">
      <MessageBubble variant="question" content={entry.question} />

      {entry.status === "pending" ? (
        <div
          role="status"
          className="flex items-center gap-2 py-2 pl-1 text-sm text-muted-foreground"
        >
          <Loader2Icon className="size-4 motion-safe:animate-spin" aria-hidden="true" />
          Retrieving evidence and generating an answer…
        </div>
      ) : null}

      {entry.status === "answered" && entry.response ? (
        <MessageBubble variant="answer" content={entry.response.answer ?? ""}>
          <div className="flex flex-col gap-2">
            <p className="text-sm font-medium text-foreground">
              Citations ({entry.response.citations.length})
            </p>
            {entry.response.citations.map((citation) => (
              <CitationCard key={citation.id} citation={citation} />
            ))}
            <ResponseMeta
              model={entry.response.meta.model}
              retrievalTimeMs={entry.response.meta.retrieval_time_ms}
              generationTimeMs={entry.response.meta.generation_time_ms}
            />
          </div>
        </MessageBubble>
      ) : null}

      {entry.status === "abstained" && entry.response ? (
        <AbstentionCard reason={entry.response.abstention_reason} />
      ) : null}

      {entry.status === "failed" && entry.error ? (
        <ErrorState error={entry.error} />
      ) : null}
    </div>
  )
}

/** Quiet meta row: model + timings, both measured server-side. */
function ResponseMeta({
  model,
  retrievalTimeMs,
  generationTimeMs,
}: {
  model: string
  retrievalTimeMs: number
  generationTimeMs: number
}) {
  return (
    <p className="flex flex-wrap items-center gap-2 pt-1 text-xs tabular-nums text-muted-foreground">
      <span>model {model}</span>
      <span aria-hidden="true">·</span>
      <span>retrieval {Math.round(retrievalTimeMs)} ms</span>
      <span aria-hidden="true">·</span>
      <span>generation {Math.round(generationTimeMs)} ms</span>
    </p>
  )
}

/** Stable per-entry identifier for the message list. */
function createEntryId(): string {
  try {
    return crypto.randomUUID()
  } catch {
    return `entry-${Date.now()}-${Math.floor(Math.random() * 1e6)}`
  }
}
