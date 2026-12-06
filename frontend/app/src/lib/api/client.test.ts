import type { AxiosAdapter } from "axios"
import { describe, expect, it } from "vitest"

import { documentLiveApi } from "@/features/documents/services/document.live.api"
import { apiBase, apiClient, buildUploadFormData } from "@/lib/api/client"
import uploadAccepted from "@/mocks/data/upload-accepted.json"

/**
 * Request-construction tests for the shared Axios client: the `/api/v1`
 * prefix and multipart body shape (one `file`, repeated `allowed_roles`).
 */
const FILE = new File(["pdf-content"], "handbook.pdf", { type: "application/pdf" })

describe("apiBase", () => {
  it("appends the canonical /api/v1 prefix to the configured base URL", () => {
    expect(apiBase()).toMatch(/\/api\/v1$/)
    expect(apiBase()).not.toMatch(/\/api\/v1\/$/)
  })
})

describe("buildUploadFormData", () => {
  it("appends the file once and uses repeated allowed_roles fields", () => {
    const form = buildUploadFormData(FILE, {
      allowed_roles: ["employee", "manager"],
      title: "Employee Handbook",
      description: "Synthetic handbook",
    })

    expect(form.getAll("file")).toHaveLength(1)
    expect((form.get("file") as File).name).toBe("handbook.pdf")
    expect(form.getAll("allowed_roles")).toEqual(["employee", "manager"])
    expect(form.get("title")).toBe("Employee Handbook")
    expect(form.get("description")).toBe("Synthetic handbook")
  })

  it("omits unset optional metadata fields", () => {
    const form = buildUploadFormData(FILE, { allowed_roles: ["manager"] })
    expect(form.get("title")).toBeNull()
    expect(form.get("description")).toBeNull()
    expect(form.getAll("allowed_roles")).toEqual(["manager"])
  })

  it("never sends identity fields (frontend must not fabricate actor identity)", () => {
    const form = buildUploadFormData(FILE, { allowed_roles: ["employee", "orgadmin", "superadmin"] })
    for (const forbidden of ["org_id", "user_id", "role", "effective_roles", "actor"]) {
      expect(form.get(forbidden)).toBeNull()
    }
  })
})

describe("Axios credential and CSRF options", () => {
  it.each(["POST", "PUT", "PATCH", "DELETE", "GET"])(
    "sends browser credentials and applies the mutation header for %s",
    async (method) => {
      const adapter: AxiosAdapter = async (config) => {
        expect(config.withCredentials).toBe(true)
        expect(config.headers.get("X-KNEXUS-CSRF")).toBe(method === "GET" ? undefined : "1")
        return { status: 200, statusText: "OK", data: {}, headers: {}, config }
      }

      await apiClient.request({ method, url: "/documents", adapter })
    },
  )

  it("sends the CSRF header on a multipart upload", async () => {
    const previousAdapter = apiClient.defaults.adapter
    apiClient.defaults.adapter = async (config) => {
      expect(config.url).toBe("/documents/upload")
      expect(config.headers.get("X-KNEXUS-CSRF")).toBe("1")
      expect(config.data).toBeInstanceOf(FormData)
      return { status: 202, statusText: "Accepted", data: uploadAccepted, headers: {}, config }
    }

    try {
      await documentLiveApi.uploadDocument(FILE, { allowed_roles: ["employee"] })
    } finally {
      apiClient.defaults.adapter = previousAdapter
    }
  })
})
