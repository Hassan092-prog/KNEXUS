import type { z } from "zod"

import { ApiError } from "@/lib/api/error"

/** Validate a live response before passing it to a feature. */
export function parseOrThrow<T>(schema: z.ZodType<T>, data: unknown): T {
  const result = schema.safeParse(data)
  if (result.success) return result.data

  if (import.meta.env.DEV) {
    console.error("[knexus] response failed contract validation", result.error.issues)
  }
  throw new ApiError({
    detail: "The backend sent an unexpected response. It may be running an incompatible version.",
  })
}
