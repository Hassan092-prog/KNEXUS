"use client"

import { useCallback, useEffect, useState } from "react"

import { ThemeContext, type Theme } from "@/components/shared/theme-context"

function getStoredTheme(): Theme {
  try {
    const stored = localStorage.getItem("knexus-theme")
    if (stored === "paper" || stored === "light" || stored === "dark") return stored
  } catch {
    // Storage may be unavailable in private browsing or embedded contexts.
  }
  return "paper"
}

export function ThemeProvider({ children }: { children: React.ReactNode }) {
  const [theme, setThemeState] = useState<Theme>(getStoredTheme)

  useEffect(() => {
    const root = document.documentElement
    root.dataset.theme = theme
    root.classList.toggle("dark", theme === "dark")
  }, [theme])

  const setTheme = useCallback((next: Theme) => {
    setThemeState(next)
    try {
      localStorage.setItem("knexus-theme", next)
    } catch {
      // ignore
    }
  }, [])

  return (
    <ThemeContext.Provider value={{ theme, setTheme }}>
      {children}
    </ThemeContext.Provider>
  )
}
