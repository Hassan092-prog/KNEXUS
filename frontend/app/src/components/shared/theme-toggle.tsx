import { BookOpenIcon, ChevronDownIcon, MoonIcon, SunIcon } from "lucide-react"

import type { Theme } from "@/components/shared/theme-context"
import { useTheme } from "@/components/shared/use-theme"
import { Button } from "@/components/ui/button"
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuRadioGroup,
  DropdownMenuRadioItem,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu"

const themes = {
  paper: { label: "Paper", icon: BookOpenIcon },
  light: { label: "Light", icon: SunIcon },
  dark: { label: "Dark", icon: MoonIcon },
} satisfies Record<Theme, { label: string; icon: typeof SunIcon }>

const themeOptions = ["paper", "light", "dark"] as const

export function ThemeToggle() {
  const { theme, setTheme } = useTheme()
  const { label, icon: ThemeIcon } = themes[theme]

  return (
    <DropdownMenu>
      <DropdownMenuTrigger asChild>
        <Button variant="outline" size="sm" aria-label={`Theme: ${label}`}>
          <ThemeIcon className="size-4" strokeWidth={1.5} aria-hidden="true" />
          <span className="hidden sm:inline">{label}</span>
          <ChevronDownIcon className="size-3" strokeWidth={1.5} aria-hidden="true" />
        </Button>
      </DropdownMenuTrigger>
      <DropdownMenuContent align="end" aria-label="Theme">
        <DropdownMenuRadioGroup value={theme}>
          {themeOptions.map((option) => {
            const { label, icon: Icon } = themes[option]
            return (
              <DropdownMenuRadioItem
                key={option}
                value={option}
                className="min-h-8 gap-2 pl-2"
                onSelect={() => setTheme(option)}
              >
                <Icon className="size-4 text-muted-foreground" strokeWidth={1.5} aria-hidden="true" />
                {label}
              </DropdownMenuRadioItem>
            )
          })}
        </DropdownMenuRadioGroup>
      </DropdownMenuContent>
    </DropdownMenu>
  )
}
