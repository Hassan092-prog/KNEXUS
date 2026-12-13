import { createContext } from "react"

export type Theme = "paper" | "light" | "dark"

export interface ThemeContextType {
  theme: Theme
  setTheme: (theme: Theme) => void
}

export const ThemeContext = createContext<ThemeContextType | undefined>(undefined)
