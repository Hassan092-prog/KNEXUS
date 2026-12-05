import { getDataMode, type DataMode } from "@/lib/api/mode"
import type { DocumentApi } from "@/features/documents/services/document.api"
import type { AssistantApi } from "@/features/assistant/services/assistant.api"
import type { AuthApi } from "@/features/auth/services/auth.api"
import { documentLiveApi } from "@/features/documents/services/document.live.api"
import { assistantLiveApi } from "@/features/assistant/services/assistant.live.api"
import { authLiveApi } from "@/features/auth/services/auth.live.api"
import { createMockDocumentApi, createMockAssistantApi, createMockAuthApi } from "@/mocks/mock-server"

/**
 * Service factory: consumers bind to the feature API
 * interfaces only. Whether the backing implementation is the live KNEXUS
 * endpoint or the canonical-fixture mock is decided here from
 * `VITE_DATA_MODE` — nothing else in the app branches on the mode.
 */

let mockDocumentApi: DocumentApi | undefined
let mockAssistantApi: AssistantApi | undefined
let mockAuthApi: AuthApi | undefined

function selectDocumentApi(): DocumentApi {
  const mode = getDataMode()
  if (mode === "live") return documentLiveApi
  mockDocumentApi ??= createMockDocumentApi()
  return mockDocumentApi
}

function selectAssistantApi(): AssistantApi {
  const mode = getDataMode()
  if (mode === "live") return assistantLiveApi
  mockAssistantApi ??= createMockAssistantApi()
  return mockAssistantApi
}

export function getDocumentApi(mode?: DataMode): DocumentApi {
  if (mode === "live") return documentLiveApi
  return selectDocumentApi()
}

export function getAssistantApi(mode?: DataMode): AssistantApi {
  if (mode === "live") return assistantLiveApi
  return selectAssistantApi()
}

export function getAuthApi(): AuthApi {
  if (getDataMode() === "live") return authLiveApi
  mockAuthApi ??= createMockAuthApi()
  return mockAuthApi
}

export const isMockMode = (): boolean => getDocumentApi() !== documentLiveApi

export { getDataMode }
export type { DataMode }
