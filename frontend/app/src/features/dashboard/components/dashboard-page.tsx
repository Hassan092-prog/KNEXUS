import { Link } from "react-router-dom"
import { ArrowRightIcon, UploadIcon } from "lucide-react"

import { Button } from "@/components/ui/button"
import { Skeleton } from "@/components/ui/skeleton"
import { PageHeader } from "@/components/shared/page-header"
import { EmptyState } from "@/components/shared/empty-state"
import { ErrorState } from "@/components/shared/error-state"
import { StatusBadge } from "@/components/shared/status-badge"
import { DocumentTypeIcon } from "@/components/shared/document-type-icon"
import { StatCard } from "@/components/shared/stat-card"
import { useDashboardOverview } from "@/features/dashboard/hooks/use-dashboard-overview"
import { UploadDialog } from "@/features/documents/components/upload-dialog"
import { DocumentCard } from "@/features/documents/components/document-card"
import { ROLE_LABELS, STATUS_LABELS } from "@/features/documents/document-labels"
import { formatDateTime } from "@/lib/utils/format"
import type { DocumentState } from "@/features/documents/types/document.types"

const statusOrder: DocumentState[] = ["complete", "processing", "queued", "failed"]

const statsGrid = "grid grid-cols-2 gap-3 sm:grid-cols-3 xl:grid-cols-6"
const totalCard = "col-span-2"

const statusCardCaption: Record<DocumentState, string> = {
  complete: "Ready for questions",
  processing: "Indexing content",
  queued: "Waiting to start",
  failed: "Requires attention",
}

function StatsSkeleton() {
  return (
    <div className={statsGrid}>
      {["total" as const, ...statusOrder].map((key) => (
        <StatCard
          key={key}
          value={<Skeleton className="h-6 w-20" />}
          label={key === "total" ? "Total documents" : STATUS_LABELS[key]}
          className={key === "total" ? totalCard : undefined}
          caption="—"
        />
      ))}
    </div>
  )
}

function RecentDocumentsSkeleton() {
  return (
    <div className="mt-8 rounded-xl border border-border bg-card p-4">
      <div className="mb-4 flex items-start justify-between gap-2">
        <p className="text-base font-medium text-foreground">
          Recent documents
        </p>
        <Skeleton className="h-4 w-24" />
      </div>
      <div className="flex flex-col gap-3">
        {[0, 1, 2, 3, 4].map((row) => (
          <div key={row} className="flex min-w-0 gap-4 overflow-hidden">
            <Skeleton className="h-8 w-12 shrink-0 rounded-lg" />
            <Skeleton className="h-4 w-32" />
            <Skeleton className="h-4 w-20" />
            <Skeleton className="h-4 w-16" />
            <Skeleton className="h-4 w-20" />
          </div>
        ))}
      </div>
    </div>
  )
}

/**
 * Real-data overview: every number is derived from `GET /api/v1/documents`
 * (pagination meta + page payloads). Nothing here invents analytics.
 * `capped` is honored so counts never imply complete corpus coverage when
 * only a partial scan has been retrieved.
 *
 * Loading, error, and populated states are mutually exclusive.
 */
export function DashboardPage() {
  const { overview, isLoading, isError, error, refetch } = useDashboardOverview()
  const data = overview

  return (
    <>
      <PageHeader
        title="Overview"
        description="See which documents are ready to search and which need attention"
        actions={
          <div className="flex flex-wrap items-center gap-2">
            <UploadDialog
              trigger={
                <Button size="sm">
                  <UploadIcon className="size-4" aria-hidden="true" />
                  Upload document
                </Button>
              }
            />
            <Button asChild variant="outline" size="sm">
              <Link to="/assistant">
                Ask the assistant
                <ArrowRightIcon className="size-4" aria-hidden="true" />
              </Link>
            </Button>
          </div>
        }
      />

      {isLoading ? (
        <>
          <StatsSkeleton />
          <RecentDocumentsSkeleton />
        </>
      ) : isError ? (
        <ErrorState
          error={error}
          onRetry={() => {
            void refetch()
          }}
        />
      ) : data ? (
        <>
          <div className={statsGrid}>
            <StatCard
              value={data.total.toLocaleString()}
              label="Total documents"
              caption="Documents you can access"
              className={totalCard}
            />
            {statusOrder.map((status) => (
              <StatCard
                key={status}
                value={data.statusCounts[status].toLocaleString()}
                label={STATUS_LABELS[status]}
                caption={statusCardCaption[status]}
              />
            ))}
          </div>

          {data.capped ? (
            <p className="mt-3 text-xs text-muted-foreground" role="status">
              Status counts cover the {data.scanned.toLocaleString()} most recent of {data.total.toLocaleString()} documents
            </p>
          ) : null}

          <section className="mt-8">
            <div className="mb-4 flex flex-wrap items-center justify-between gap-2">
              <h2 className="text-base font-medium text-foreground">Recent documents</h2>
              <Button asChild variant="ghost" size="sm">
                <Link to="/documents">
                  View all documents
                  <ArrowRightIcon className="size-4" aria-hidden="true" />
                </Link>
              </Button>
            </div>

            {data.total === 0 ? (
              <EmptyState
                variant="surface"
                title="No documents yet"
                description="Accessible documents appear here after upload"
                action={
                  <Button asChild variant="outline" size="sm">
                    <Link to="/documents">Open the document library</Link>
                  </Button>
                }
              />
            ) : (
              <>
                <div className="hidden overflow-hidden rounded-xl border border-border bg-card lg:block">
                  <table aria-label="Recent documents" className="w-full text-sm">
                    <thead>
                      <tr className="bg-muted/50 border-b border-border">
                        <th scope="col" className="w-14 px-3 py-3 text-left text-xs font-medium text-muted-foreground">
                          Type
                        </th>
                        <th scope="col" className="px-3 py-3 text-left text-xs font-medium text-muted-foreground">
                          Title
                        </th>
                        <th scope="col" className="w-28 px-3 py-3 text-left text-xs font-medium text-muted-foreground">
                          Status
                        </th>
                        <th scope="col" className="w-16 px-3 py-3 text-right text-xs font-medium text-muted-foreground">
                          Chunks
                        </th>
                        <th scope="col" className="w-40 px-3 py-3 text-right text-xs font-medium text-muted-foreground">
                          Created
                        </th>
                      </tr>
                    </thead>
                    <tbody>
                      {data.recent.map((document) => (
                        <tr
                          key={document.id}
                          className="border-b border-border last:border-0 transition-colors hover:bg-muted/50 focus-within:bg-muted/50"
                        >
                          <td className="px-3 py-3">
                            <DocumentTypeIcon sourceType={document.source_type} />
                          </td>
                          <td className="px-3 py-3">
                            <Link
                              to={`/documents/${document.id}`}
                              className="wrap-anywhere font-medium text-foreground outline-none hover:underline focus-visible:ring-2 focus-visible:ring-ring"
                            >
                              {document.title}
                            </Link>
                            <p className="mt-1 text-xs text-muted-foreground">
                              {document.allowed_roles.map((role) => ROLE_LABELS[role]).join(", ")}
                            </p>
                          </td>
                          <td className="px-3 py-3">
                            <StatusBadge status={document.status} />
                          </td>
                          <td className="px-3 py-3 text-right tabular-nums text-xs text-muted-foreground">
                            {document.chunk_count.toLocaleString()}
                          </td>
                          <td className="px-3 py-3 text-right tabular-nums text-xs text-muted-foreground">
                            {formatDateTime(document.created_at)}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
                <div className="grid gap-3 lg:hidden">
                  {data.recent.map((document) => (
                    <DocumentCard key={document.id} document={document} />
                  ))}
                </div>
              </>
            )}
          </section>
        </>
      ) : null}
    </>
  )
}
