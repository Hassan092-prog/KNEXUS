import { act, render, screen } from "@testing-library/react"
import userEvent from "@testing-library/user-event"
import { AxiosError, type AxiosResponse, type InternalAxiosRequestConfig } from "axios"
import { createMemoryRouter, RouterProvider } from "react-router-dom"
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"

import { AppProviders } from "@/app/providers/app-providers"
import { createAppRoutes } from "@/app/router"
import { apiClient } from "@/lib/api/client"
import invalidCredentials from "@/mocks/data/auth-invalid-credentials.json"
import loginResponse from "@/mocks/data/auth-login.json"
import meResponse from "@/mocks/data/auth-me.json"
import tooManyAttempts from "@/mocks/data/auth-too-many-attempts.json"
import unauthenticated from "@/mocks/data/auth-unauthenticated.json"

const settings = vi.hoisted(() => ({
  authMode: "session" as "session" | "demo",
  dataMode: "live" as "live" | "mock",
}))

vi.mock(import("@/lib/env"), async (importOriginal) => {
  const { env } = await importOriginal()
  return {
    env: {
      ...env,
      get dataMode() {
        return settings.dataMode
      },
      get authMode() {
        return settings.authMode
      },
    },
  }
})

const defaultAdapter = apiClient.defaults.adapter
const emptyDocuments = { data: [], meta: { total: 0, offset: 0, limit: 20 } }

function serve(config: InternalAxiosRequestConfig, data: unknown, status = 200): AxiosResponse {
  const response = { data, status, statusText: "", headers: {}, config }
  if (status >= 400) throw new AxiosError("Request failed", undefined, config, undefined, response)
  return response
}

type RouteHandler = (config: InternalAxiosRequestConfig) => AxiosResponse | Promise<AxiosResponse>

function setupApi(routes: Record<string, RouteHandler> = {}) {
  const adapter = vi.fn(async (config: InternalAxiosRequestConfig) => {
    const route = routes[config.url ?? ""]
    if (route) return route(config)
    if (config.url === "/auth/me") return serve(config, unauthenticated, 401)
    if (config.url === "/documents") return serve(config, emptyDocuments)
    throw new Error(`Unexpected request to ${config.url}`)
  })
  apiClient.defaults.adapter = adapter
  return adapter
}

function pendingResponse() {
  let release = () => {}
  const promise = new Promise<void>((resolve) => { release = resolve })
  return { promise, release }
}

function renderApp(path: string) {
  const router = createMemoryRouter(createAppRoutes(), { initialEntries: [path] })
  render(<AppProviders><RouterProvider router={router} /></AppProviders>)
  return router
}

async function fillLoginForm(password: string) {
  const user = userEvent.setup()
  await user.type(screen.getByLabelText("Email"), meResponse.email)
  await user.type(screen.getByLabelText("Password"), password)
  return user
}

beforeEach(() => {
  settings.authMode = "session"
  settings.dataMode = "live"
})

afterEach(() => {
  apiClient.defaults.adapter = defaultAdapter
})

describe("session authentication", () => {
  it.each([
    { role: "employee", effective_roles: ["employee"], visible: false },
    { role: "manager", effective_roles: ["manager", "employee"], visible: false },
    { role: "orgadmin", effective_roles: ["orgadmin", "manager", "employee"], visible: true },
    { role: "superadmin", effective_roles: ["superadmin", "orgadmin", "manager", "employee"], visible: true },
  ])("shows the API documentation link to $role: $visible", async ({ role, effective_roles, visible }) => {
    setupApi({ "/auth/me": (config) => serve(config, { ...meResponse, role, effective_roles }) })
    renderApp("/")

    await screen.findByRole("heading", { name: "Overview" })
    expect(screen.getByRole("link", { name: "Assistant" })).toBeInTheDocument()
    expect(screen.queryAllByRole("link", { name: "API documentation" })).toHaveLength(visible ? 1 : 0)
    expect(screen.queryAllByRole("heading", { name: "System" })).toHaveLength(visible ? 1 : 0)
  })

  it("redirects an unauthenticated startup to login and signs in successfully", async () => {
    const login = pendingResponse()
    const adapter = setupApi({
      "/auth/login": async (config) => {
        await login.promise
        return serve(config, loginResponse)
      },
    })
    const router = renderApp("/documents")

    await screen.findByRole("heading", { name: "Sign in to KNEXUS" })
    expect(router.state.location.pathname).toBe("/login")
    expect(screen.getByLabelText("Organization")).toHaveValue("knexus-demo")
    expect(adapter.mock.calls.map(([config]) => config.url)).toEqual(["/auth/me"])

    const user = await fillLoginForm("example password")
    await user.click(screen.getByRole("button", { name: "Sign in" }))
    expect(screen.getByRole("button", { name: "Signing in…" })).toBeDisabled()
    login.release()

    expect(await screen.findByRole("heading", { name: "Overview" })).toBeInTheDocument()
    expect(screen.getByText("Demo Employee")).toBeInTheDocument()
    expect(screen.getByText("Employee")).toBeInTheDocument()
    expect(screen.getByRole("link", { name: "Documents" })).toBeInTheDocument()
    expect(screen.getByRole("link", { name: "Assistant" })).toBeInTheDocument()
    expect(router.state.location.pathname).toBe("/")

    const request = adapter.mock.calls.find(([config]) => config.url === "/auth/login")?.[0]
    expect(request?.method).toBe("post")
    expect(request?.withCredentials).toBe(true)
    expect(request?.headers.get("X-KNEXUS-CSRF")).toBe("1")
    expect(JSON.parse(request?.data)).toEqual({
      organization_slug: "knexus-demo",
      email: meResponse.email,
      password: "example password",
    })
  })

  it.each([
    { status: 401, fixture: invalidCredentials, message: "Invalid organization, email or password" },
    { status: 429, fixture: tooManyAttempts, message: "Too many attempts, try again later" },
  ])("displays the $status login message and allows another attempt", async ({ status, fixture, message }) => {
    setupApi({ "/auth/login": (config) => serve(config, fixture, status) })
    const router = renderApp("/login")

    await screen.findByRole("heading", { name: "Sign in to KNEXUS" })
    const user = await fillLoginForm("wrong password")
    await user.click(screen.getByRole("button", { name: "Sign in" }))

    expect(await screen.findByRole("alert")).toHaveTextContent(message)
    expect(screen.getByRole("button", { name: "Sign in" })).toBeEnabled()
    expect(router.state.location.pathname).toBe("/login")
  })

  it("restores the direct me response and logs out through the API", async () => {
    const adapter = setupApi({
      "/auth/me": (config) => serve(config, meResponse),
      "/auth/logout": (config) => serve(config, "", 204),
    })
    const router = renderApp("/assistant")
    const logout = await screen.findByRole("button", { name: "Logout" })
    expect(screen.getByText("Demo Employee")).toBeInTheDocument()
    expect(router.state.location.pathname).toBe("/assistant")

    await userEvent.click(logout)

    expect(await screen.findByRole("heading", { name: "Sign in to KNEXUS" })).toBeInTheDocument()
    expect(router.state.location.pathname).toBe("/login")
    expect(screen.queryByText("Demo Employee")).toBeNull()
    const request = adapter.mock.calls.find(([config]) => config.url === "/auth/logout")?.[0]
    expect(request?.method).toBe("post")
    expect(request?.headers.get("X-KNEXUS-CSRF")).toBe("1")
    expect(request?.data).toBeUndefined()
  })

  it("clears the signed-in session when a workspace request returns 401", async () => {
    setupApi({
      "/auth/me": (config) => serve(config, meResponse),
      "/documents": (config) => serve(config, unauthenticated, 401),
    })
    const router = renderApp("/assistant")
    await screen.findByRole("button", { name: "Logout" })
    await userEvent.click(screen.getByRole("link", { name: "Documents" }))

    expect(await screen.findByRole("heading", { name: "Sign in to KNEXUS" })).toBeInTheDocument()
    expect(router.state.location.pathname).toBe("/login")
    expect(screen.queryByText("Demo Employee")).toBeNull()
  })

  it("ignores a late 401 from a previous session after another sign-in", async () => {
    const oldRequest = pendingResponse()
    const adapter = setupApi({
      "/auth/me": (config) => serve(config, meResponse),
      "/auth/logout": (config) => serve(config, "", 204),
      "/auth/login": (config) => serve(config, loginResponse),
      "/query": async (config) => {
        await oldRequest.promise
        return serve(config, unauthenticated, 401)
      },
    })
    const router = renderApp("/assistant")
    const logout = await screen.findByRole("button", { name: "Logout" })
    const request = apiClient.post("/query", { question: "What is the policy?" }).catch(() => undefined)
    await userEvent.click(logout)
    expect(adapter.mock.calls.some(([config]) => config.url === "/query")).toBe(true)
    await screen.findByRole("heading", { name: "Sign in to KNEXUS" })
    const user = await fillLoginForm("example password")
    await user.click(screen.getByRole("button", { name: "Sign in" }))
    await screen.findByRole("heading", { name: "Overview" })

    await act(async () => {
      oldRequest.release()
      await request
    })

    expect(router.state.location.pathname).toBe("/")
    expect(screen.getByRole("button", { name: "Logout" })).toBeInTheDocument()
  })

  it("skips auth requests and has no login page in demo mode", async () => {
    settings.authMode = "demo"
    const adapter = setupApi()
    const router = renderApp("/login")

    expect(screen.getByText("Page not found")).toBeInTheDocument()
    expect(screen.queryByRole("heading", { name: "Sign in to KNEXUS" })).toBeNull()
    await act(() => router.navigate("/assistant"))
    expect(screen.getByRole("textbox", { name: "Question for the knowledge assistant" })).toBeInTheDocument()
    expect(screen.queryByRole("button", { name: "Logout" })).toBeNull()
    expect(adapter).not.toHaveBeenCalled()
  })

  it("signs in and out with fixture credentials in mock data mode", async () => {
    settings.dataMode = "mock"
    const adapter = setupApi()
    const router = renderApp("/")

    await screen.findByRole("heading", { name: "Sign in to KNEXUS" })
    const user = await fillLoginForm("mock-password")
    await user.click(screen.getByRole("button", { name: "Sign in" }))
    expect(await screen.findByRole("heading", { name: "Overview" })).toBeInTheDocument()

    await user.click(screen.getByRole("button", { name: "Logout" }))
    expect(await screen.findByRole("heading", { name: "Sign in to KNEXUS" })).toBeInTheDocument()
    expect(router.state.location.pathname).toBe("/login")
    expect(adapter).not.toHaveBeenCalled()
  })
})
