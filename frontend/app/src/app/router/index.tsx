import type { RouteObject } from "react-router-dom"

import { RootLayout } from "@/app/layouts/root-layout"
import { NotFoundPage } from "@/app/router/not-found-page"
import { DashboardPage } from "@/features/dashboard/components/dashboard-page"
import { DocumentLibraryPage } from "@/features/documents/components/document-library-page"
import { DocumentDetailPage } from "@/features/documents/components/document-detail-page"
import { AssistantPage } from "@/features/assistant/components/assistant-page"
import { LoginPage } from "@/features/auth/components/login-page"
import { RequireSession } from "@/features/auth/components/require-session"
import { env } from "@/lib/env"

export function createAppRoutes(): RouteObject[] {
  const workspace: RouteObject = {
    element: <RootLayout />,
    children: [
      { index: true, element: <DashboardPage /> },
      { path: "documents", element: <DocumentLibraryPage /> },
      { path: "documents/:documentId", element: <DocumentDetailPage /> },
      { path: "assistant", element: <AssistantPage /> },
      { path: "*", element: <NotFoundPage /> },
    ],
  }

  if (env.authMode === "demo") return [workspace]

  return [
    { path: "login", element: <LoginPage /> },
    { element: <RequireSession />, children: [workspace] },
  ]
}
