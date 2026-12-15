"use client"

import { ExternalLinkIcon, EyeIcon, XIcon } from "lucide-react"
import { useParams } from "next/navigation"
import { useState } from "react"

import { Button } from "@/components/ui/button"
import { Sheet, SheetClose, SheetContent, SheetDescription, SheetHeader, SheetTitle } from "@/components/ui/sheet"

// The page a Write or Edit produced, when it is one the cockpit can show.
export function artifactPath(tool: string | null | undefined, detail: string | null | undefined): string | null {
  if ((tool !== "Write" && tool !== "Edit") || !detail) return null
  const path = detail.slice(tool.length + 1)
  return path.toLowerCase().endsWith(".html") ? path : null
}

export function ArtifactButton({ path }: { path: string }) {
  const { id } = useParams<{ id: string }>()
  const [open, setOpen] = useState(false)
  const name = path.split("/").pop()
  const src = `/api/sessions/${encodeURIComponent(id)}/artifact?path=${encodeURIComponent(path)}`
  return (
    <>
      <Button variant="outline" size="sm" className="min-h-11 shrink-0 sm:min-h-0" onClick={() => setOpen(true)}>
        <EyeIcon />
        Ver
      </Button>
      <Sheet open={open} onOpenChange={setOpen}>
        <SheetContent
          showCloseButton={false}
          className="gap-0 data-[side=right]:w-full data-[side=right]:sm:max-w-[min(90vw,1400px)]"
        >
          <div className="flex items-start gap-1 border-b pr-2">
            <SheetHeader className="min-w-0 flex-1">
              <SheetTitle className="truncate">{name}</SheetTitle>
              <SheetDescription className="truncate font-mono text-xs">{path}</SheetDescription>
            </SheetHeader>
            <Button
              variant="ghost"
              size="icon"
              className="mt-2 size-11 shrink-0"
              aria-label="Abrir em aba nova"
              asChild
            >
              <a href={src} target="_blank" rel="noopener noreferrer">
                <ExternalLinkIcon />
              </a>
            </Button>
            <SheetClose asChild>
              <Button variant="ghost" size="icon" className="mt-2 size-11 shrink-0" aria-label="Fechar">
                <XIcon />
              </Button>
            </SheetClose>
          </div>
          {/* No allow-same-origin: the page gets an opaque origin, so it cannot reach the cockpit or its API. */}
          {/* Safari gives an iframe that is itself a flex item no height: it fills a sized box instead. */}
          <div className="relative min-h-0 flex-1">
            <iframe
              title={name}
              src={src}
              sandbox="allow-scripts"
              className="absolute inset-0 size-full bg-background"
            />
          </div>
        </SheetContent>
      </Sheet>
    </>
  )
}
