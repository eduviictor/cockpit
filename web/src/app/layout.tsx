import { readFileSync } from "node:fs"
import { join } from "node:path"

import type { Metadata, Viewport } from "next"
import { B612, B612_Mono, Inter } from "next/font/google"

import { NoPinchZoom } from "@/components/no-pinch-zoom"
import { ThemeProvider } from "@/components/theme-provider"
import { Toaster } from "@/components/ui/sonner"
import { TooltipProvider } from "@/components/ui/tooltip"
import { brand } from "@/lib/brand"
import "./globals.css"

const body = Inter({ variable: "--font-body", subsets: ["latin"] })
// B612 was drawn for Airbus cockpit displays: unambiguous digits at small sizes.
const display = B612({ variable: "--font-display", subsets: ["latin"], weight: ["400", "700"] })
const code = B612_Mono({ variable: "--font-code", subsets: ["latin"], weight: "400" })

const appleIcon = `data:image/png;base64,${readFileSync(join(process.cwd(), "public/apple-touch-icon.png")).toString("base64")}`

export const metadata: Metadata = {
  title: { default: brand.name, template: `%s | ${brand.name}` },
  description: brand.tagline,
  // iOS 27 "Add to Home Screen" fetches the touch icon and still shows a letter; inlined, it works.
  icons: { icon: "/icon-32.png?v=2", apple: { url: appleIcon, sizes: "180x180" } },
  appleWebApp: { title: brand.name, statusBarStyle: "default" },
}

// Lets the page use the iPhone safe areas when it runs from the home screen, and keeps it from zooming like a page.
export const viewport: Viewport = {
  viewportFit: "cover",
  maximumScale: 1,
  userScalable: false,
  // Same as --background in globals.css: the browser bar blends into the page.
  /* eslint-disable no-restricted-syntax -- metadata, outside CSS */
  themeColor: [
    { media: "(prefers-color-scheme: light)", color: "#f4f6f9" },
    { media: "(prefers-color-scheme: dark)", color: "#0b0e14" },
  ],
  /* eslint-enable no-restricted-syntax */
}

export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    <html
      lang="pt-BR"
      suppressHydrationWarning
      className={`${body.variable} ${display.variable} ${code.variable} antialiased`}
    >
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
