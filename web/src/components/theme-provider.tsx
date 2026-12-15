"use client"

import { ThemeProvider as NextThemesProvider, useTheme } from "next-themes"
import { useEffect } from "react"

// The metadata picks the bar color from the system theme; the app's own choice can differ, so it follows the page.
function ThemeColor() {
  const { resolvedTheme } = useTheme()
  useEffect(() => {
    const color = getComputedStyle(document.documentElement).getPropertyValue("--background").trim()
    if (!color) return
    for (const meta of document.querySelectorAll('meta[name="theme-color"]')) meta.setAttribute("content", color)
  }, [resolvedTheme])
  return null
}

export function ThemeProvider({ children }: { children: React.ReactNode }) {
  return (
    <NextThemesProvider attribute="class" defaultTheme="system" enableSystem disableTransitionOnChange>
      <ThemeColor />
      {children}
    </NextThemesProvider>
  )
}
