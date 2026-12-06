import { apiClient, buildUploadFormData } from "@/lib/api/client"
import {
  documentDetailSchema,
  documentListSchema,
  documentStatusSchema,
  uploadAcceptedSchema,
} from "@/lib/api/contracts"
import { parseOrThrow } from "@/lib/api/parse-response"

import type { UploadTransferOptions } from "@/features/documents/services/document.api"
import type {
  DocumentDetail,
  DocumentListParams,
  DocumentListResponse,
  DocumentStatusResponse,
  UploadAcceptedResponse,
  UploadMetadataInput,
} from "@/features/documents/types/document.types"

/** Live document operations with contract validation at the API boundary. */
export const documentLiveApi = {
  async listDocuments(params: DocumentListParams = {}): Promise<DocumentListResponse> {
    const response = await apiClient.get("/documents", {
      params: { ...(params.limit !== undefined ? { limit: params.limit } : {}), ...(params.offset !== undefined ? { offset: params.offset } : {}) },
    })
    return parseOrThrow(documentListSchema, response.data)
  },

  async getDocument(documentId: string): Promise<DocumentDetail> {
    const response = await apiClient.get(`/documents/${encodeURIComponent(documentId)}`)
    return parseOrThrow(documentDetailSchema, response.data)
  },

  async getDocumentStatus(documentId: string): Promise<DocumentStatusResponse> {
    const response = await apiClient.get(`/documents/${encodeURIComponent(documentId)}/status`)
    return parseOrThrow(documentStatusSchema, response.data)
  },

  async uploadDocument(
    file: File,
    metadata: UploadMetadataInput,
    options?: UploadTransferOptions,
  ): Promise<UploadAcceptedResponse> {
    const form = buildUploadFormData(file, metadata)
    const response = await apiClient.post("/documents/upload", form, {
      onUploadProgress: options?.onProgress
        ? (event) => {
            const percent = event.total === undefined || event.total === 0
              ? undefined
              : Math.round((event.loaded / event.total) * 100)
            if (percent !== undefined) {
              options.onProgress?.(percent)
            }
          }
        : undefined,
    })
    return parseOrThrow(uploadAcceptedSchema, response.data)
  },
}
