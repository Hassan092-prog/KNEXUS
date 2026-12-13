import { BrandMark } from "@/components/shared/brand-mark"

export function MessageBubble({
  variant,
  content,
  children,
}: {
  variant: "question" | "answer"
  content: string
  children?: React.ReactNode
}) {
  if (variant === "question") {
    return (
      <div className="max-w-[84%] self-end rounded-2xl rounded-br-md border border-border bg-muted px-4 py-3">
        <p className="sr-only">Your question</p>
        <p className="text-sm leading-relaxed wrap-anywhere whitespace-pre-wrap sm:text-base">{content}</p>
      </div>
    )
  }

  return (
    <div className="grid min-w-0 grid-cols-[auto_minmax(0,1fr)] items-start gap-2 sm:gap-3">
      <BrandMark className="size-6 sm:size-7" />
      <div className="flex min-w-0 flex-col gap-3">
        <div>
          <p className="text-sm leading-6 font-semibold">KNEXUS<span className="sr-only"> answer</span></p>
          <p className="mt-1 text-sm leading-relaxed wrap-anywhere whitespace-pre-wrap sm:text-base">
            {renderAnswerMarkers(content)}
          </p>
        </div>
        {children}
      </div>
    </div>
  )
}

function renderAnswerMarkers(answer: string): React.ReactNode[] {
  return answer.split(/(\[\d+\])/g).map((piece, index) => {
    if (/^\[\d+\]$/.test(piece)) {
      return (
        <span
          key={`${piece}-${index}`}
          className="mx-0.5 whitespace-nowrap font-mono text-xs font-medium tabular-nums text-reference"
          title="Citation reference"
        >
          {piece}
        </span>
      )
    }
    return <span key={`text-${index}`}>{piece}</span>
  })
}
