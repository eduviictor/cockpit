import type { Metadata, Viewport } from "next"
import { Inter, JetBrains_Mono } from "next/font/google"

import { NoPinchZoom } from "@/components/no-pinch-zoom"
import { ThemeProvider } from "@/components/theme-provider"
import { Toaster } from "@/components/ui/sonner"
import { TooltipProvider } from "@/components/ui/tooltip"
import { brand } from "@/lib/brand"
import "./globals.css"

const body = Inter({ variable: "--font-body", subsets: ["latin"] })
const code = JetBrains_Mono({ variable: "--font-code", subsets: ["latin"], weight: ["400", "500"] })

export const metadata: Metadata = {
  title: { default: brand.name, template: `%s | ${brand.name}` },
  description: brand.tagline,
  appleWebApp: { title: brand.name, statusBarStyle: "default" },
}

// Lets the page use the iPhone safe areas when it runs from the home screen, and keeps it from zooming like a page.
export const viewport: Viewport = { viewportFit: "cover", maximumScale: 1, userScalable: false }

export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    <html lang="pt-BR" suppressHydrationWarning className={`${body.variable} ${code.variable} antialiased`}>
      <body className="min-h-svh">
        <ThemeProvider>
          <TooltipProvider>
            {children}
            <Toaster />
            <NoPinchZoom />
          </TooltipProvider>
        </ThemeProvider>
      </body>
    </html>
  )
}
