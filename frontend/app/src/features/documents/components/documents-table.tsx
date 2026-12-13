import { Link } from "react-router-dom"

import { Table, TableBody, TableCaption, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table"
import { StatusBadge } from "@/components/shared/status-badge"
import { DocumentTypeIcon } from "@/components/shared/document-type-icon"
import { CopyIdButton } from "@/components/shared/copy-id-button"
import { ROLE_LABELS } from "@/features/documents/document-labels"
import { formatDate } from "@/lib/utils/format"
import type { DocumentSummary } from "@/features/documents/types/document.types"

/**
 * Responsive document table for `lg` and wider viewports. Every cell shows a
 * contract-defined DocumentSummary field; the title links to the detail page
 * and a copy-ID action is available without navigation.
 *
 * On smaller screens the parent renders `DocumentsGrid` instead — tables never
 * scroll horizontally on mobile.
 */
export function DocumentsTable({
  documents,
  caption,
}: {
  documents: DocumentSummary[]
  caption?: string
}) {
  return (
    <Table className="[&_td]:px-3 [&_td]:py-3 [&_th]:px-3 [&_th]:text-xs [&_th]:text-muted-foreground">
      <TableCaption className="sr-only">{caption}</TableCaption>
      <TableHeader className="bg-muted/50">
        <TableRow>
          <TableHead className="w-12">
            <span className="sr-only">File type</span>
          </TableHead>
          <TableHead className="min-w-32">Title</TableHead>
          <TableHead className="w-28">Status</TableHead>
          <TableHead className="hidden min-w-32 sm:table-cell">Access</TableHead>
          <TableHead className="w-20 text-right">Chunks</TableHead>
          <TableHead className="w-40 text-right">Created</TableHead>
          <TableHead className="w-10 text-right">
            <span className="sr-only">Actions</span>
          </TableHead>
        </TableRow>
      </TableHeader>
      <TableBody>
        {documents.map((document) => (
          <TableRow key={document.id} className="group focus-within:bg-muted/50">
            <TableCell>
              <DocumentTypeIcon sourceType={document.source_type} />
            </TableCell>
            <TableCell className="whitespace-normal">
              <Link
                to={`/documents/${document.id}`}
                className="wrap-anywhere font-medium text-foreground outline-none hover:underline focus-visible:ring-2 focus-visible:ring-ring"
              >
                {document.title}
                <span className="sr-only"> — open document details</span>
              </Link>
            </TableCell>
            <TableCell>
              <StatusBadge status={document.status} />
            </TableCell>
            <TableCell className="text-xs whitespace-normal text-muted-foreground">
              <span>{document.allowed_roles.map((role) => ROLE_LABELS[role]).join(", ")}</span>
            </TableCell>
            <TableCell className="text-right text-xs tabular-nums text-muted-foreground">{document.chunk_count.toLocaleString()}</TableCell>
            <TableCell className="text-right tabular-nums text-xs text-muted-foreground">
              {formatDate(document.created_at)}
            </TableCell>
            <TableCell className="text-right">
              <CopyIdButton
                value={document.id}
                label={`Copy document ID for ${document.title}`}
                className="opacity-75 transition-opacity group-hover:opacity-100 focus-visible:opacity-100"
              />
            </TableCell>
          </TableRow>
        ))}
      </TableBody>
    </Table>
  )
}
