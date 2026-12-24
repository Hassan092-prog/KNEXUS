import { useContext } from "react"
import { Link, NavLink } from "react-router-dom"
import { cn } from "@/lib/utils"

import { BrandMark } from "@/components/shared/brand-mark"
import {
  Sheet,
  SheetContent,
  SheetDescription,
  SheetHeader,
  SheetTitle,
} from "@/components/ui/sheet"
import { navSectionsFor } from "@/components/layout/nav-config"
import { SessionContext } from "@/features/auth/session-context"
import { getDataMode } from "@/lib/api"

function SidebarBrand() {
  return (
    <Link
      to="/"
      className="flex items-center gap-2 rounded-md px-2 py-2 outline-none focus-visible:ring-2 focus-visible:ring-ring"
    >
      <BrandMark className="size-9" />
      <span className="flex flex-col leading-tight">
        <span className="font-heading text-base font-semibold text-foreground">
          KNEXUS
        </span>
        <span className="text-xs text-muted-foreground">Enterprise knowledge</span>
      </span>
    </Link>
  )
}

function SectionHeading({ label }: { label: string }) {
  return (
    <h2 className="mb-1 px-3 text-xs font-medium text-muted-foreground">
      {label}
    </h2>
  )
}

function SidebarNavLinks({ onNavigate }: { onNavigate?: () => void }) {
  const session = useContext(SessionContext)
  const linkClass = "flex h-9 items-center gap-2 rounded-md border border-transparent px-3 text-sm outline-none transition-colors focus-visible:ring-2 focus-visible:ring-ring"

  return (
    <nav aria-label="Primary" className="flex flex-col gap-6">
      {navSectionsFor(session?.user).map((section) => {
        return (
          <div key={section.key} className="flex flex-col gap-1">
            <SectionHeading label={section.label} />
            {section.items.map((item) => {
              const Icon = item.icon
              if (item.external) {
                return (
                  <a
                    key={item.label}
                    href={item.href}
                    target="_blank"
                    rel="noreferrer"
                    onClick={onNavigate}
                    className={cn(linkClass, "text-muted-foreground hover:bg-muted hover:text-sidebar-foreground")}
                  >
                    <Icon className="size-4 shrink-0" strokeWidth={1.5} aria-hidden="true" />
                    <span className="truncate">{item.label}</span>
                  </a>
                )
              }
              return (
                <NavLink
                  key={item.label}
                  to={item.to}
                  end={item.end}
                  onClick={onNavigate}
                  className={({ isActive }) =>
                    cn(
                      linkClass,
                      isActive
                        ? "border-sidebar-border bg-sidebar-accent font-medium text-sidebar-accent-foreground"
                        : "text-muted-foreground hover:bg-muted hover:text-sidebar-foreground",
                    )
                  }
                >
                  <Icon className="size-4 shrink-0" strokeWidth={1.5} aria-hidden="true" />
                  <span className="truncate">{item.label}</span>
                </NavLink>
              )
            })}
          </div>
        )
      })}
    </nav>
  )
}

function SidebarFooterNote() {
  const mode = getDataMode()

  return (
    <div className="mt-auto border-t border-sidebar-border px-3 pt-4">
      <p className="flex items-center gap-2 text-xs text-muted-foreground">
        <span
          aria-hidden="true"
          className={
            mode === "mock"
              ? "size-1.5 rounded-full bg-current"
              : "size-1.5 rounded-full bg-status-complete-foreground"
          }
        />
        {mode === "mock" ? "Demo data" : "Live API"}
      </p>
    </div>
  )
}

function SidebarBody({ onNavigate }: { onNavigate?: () => void }) {
  return (
    <div className="flex h-full flex-col gap-6 p-4">
      <SidebarBrand />
      <SidebarNavLinks onNavigate={onNavigate} />
      <SidebarFooterNote />
    </div>
  )
}

/**
 * Persistent navigation sidebar (`lg` breakpoint and above) composed with a
 * Radix-powered Sheet drawer for smaller screens. The static aside is
 * `lg:flex hidden`, while the Sheet is manually controlled from the header's
 * menu button.
 */
export function AppSidebar({
  mobileOpen,
  onMobileOpenChange,
}: {
  mobileOpen: boolean
  onMobileOpenChange: (open: boolean) => void
}) {
  return (
    <>
      <aside className="fixed inset-y-0 left-0 z-30 hidden w-[248px] border-r border-sidebar-border bg-sidebar lg:block">
        <SidebarBody />
      </aside>

      <Sheet open={mobileOpen} onOpenChange={onMobileOpenChange}>
        <SheetContent
          side="left"
          className="w-72 gap-0 border-sidebar-border bg-sidebar p-0 lg:hidden"
          aria-label="Navigation menu"
        >
          <SheetHeader className="sr-only">
            <SheetTitle>KNEXUS navigation</SheetTitle>
            <SheetDescription>Primary application navigation</SheetDescription>
          </SheetHeader>
          <SidebarBody onNavigate={() => onMobileOpenChange(false)} />
        </SheetContent>
      </Sheet>
    </>
  )
}
