import type { AuthUser, DocumentRole } from "@/lib/api/contracts"
import { env } from "@/lib/env"
import {
  LayoutDashboardIcon,
  LibraryBigIcon,
  MessageSquareTextIcon,
  BookIcon,
  type LucideIcon,
} from "lucide-react"

/** Route metadata shared by the sidebar and header breadcrumbs. */

export interface NavItem {
  label: string
  to: string
  /** Match the path exactly (top-level routes). */
  end: boolean
  icon: LucideIcon
  /** Section group for sidebar rendering. */
  section?: string
  /** External link (rendered as an anchor, not a router link). */
  external?: boolean
  /** Destination for external items. */
  href?: string
  /** Show only to users holding this role (inherited roles count). */
  requiredRole?: DocumentRole
}

export interface NavSection {
  key: string
  label: string
  items: NavItem[]
}

export const navItems: NavItem[] = [
  { label: "Overview", to: "/", end: true, icon: LayoutDashboardIcon, section: "workspace" },
  { label: "Documents", to: "/documents", end: false, icon: LibraryBigIcon, section: "workspace" },
  { label: "Assistant", to: "/assistant", end: false, icon: MessageSquareTextIcon, section: "workspace" },
  {
    label: "API documentation",
    to: "",
    end: false,
    icon: BookIcon,
    section: "system",
    external: true,
    href: `${env.apiBaseUrl}/docs`,
    requiredRole: "orgadmin",
  },
]

export const navSections: NavSection[] = [
  {
    key: "workspace",
    label: "Workspace",
    items: navItems.filter((item) => item.section === "workspace"),
  },
  {
    key: "system",
    label: "System",
    items: navItems.filter((item) => item.section === "system"),
  },
]

/**
 * Sections for the signed-in user. Without a user (demo auth mode has no
 * session) nothing is filtered. This only tidies the menu: access itself is
 * enforced by the server.
 */
export function navSectionsFor(user: AuthUser | null | undefined): NavSection[] {
  if (!user) return navSections
  return navSections
    .map((section) => ({
      ...section,
      items: section.items.filter(
        (item) => !item.requiredRole || user.effective_roles.includes(item.requiredRole),
      ),
    }))
    .filter((section) => section.items.length > 0)
}

export interface BreadcrumbItem {
  label: string
  href?: string
}

/**
 * Breadcrumb labels per path; document-id segments collapse to a generic
 * label here — the details page surfaces the real document title itself.
 */
export function resolveBreadcrumbs(pathname: string): BreadcrumbItem[] {
  if (pathname === "/") return [{ label: "Overview" }]
  if (pathname === "/documents") return [{ label: "Documents" }]
  if (pathname === "/assistant") return [{ label: "Assistant" }]
  if (pathname.startsWith("/documents/")) {
    return [
      { label: "Documents", href: "/documents" },
      { label: "Details" },
    ]
  }
  return [{ label: "Not found" }]
}
