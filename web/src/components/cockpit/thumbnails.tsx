"use client"

import { cn } from "cn"
import { XIcon } from "lucide-react"
import { useState } from "react"

import { Button } from "@/components/ui/button"
import { Dialog, DialogClose, DialogContent, DialogTitle } from "@/components/ui/dialog"
import type { EntryImage } from "@/lib/api"

const source = (image: EntryImage) => `data:${image.media_type};base64,${image.data}`

// Small enough to keep the conversation readable; a tap opens the full image.
export function Thumbnails({ images, className }: { images: EntryImage[]; className?: string }) {
  const [shown, setShown] = useState<number | null>(null)
  if (images.length === 0) return null
  return (
    <>
      <ul aria-label="Imagens" className={cn("flex flex-wrap gap-2", className)}>
        {images.map((image, index) => (
          <li key={index}>
            <button
              type="button"
              aria-label={`Ampliar imagem ${index + 1}`}
              onClick={() => setShown(index)}
              className="block overflow-hidden rounded-md border focus-visible:ring-3 focus-visible:ring-ring/50 focus-visible:outline-none"
            >
              {/* eslint-disable-next-line @next/next/no-img-element -- an inline data URL, nothing to optimize */}
              <img src={source(image)} alt="" className="size-16 object-cover" />
            </button>
          </li>
        ))}
      </ul>
      <Dialog open={shown !== null} onOpenChange={(open) => !open && setShown(null)}>
        <DialogContent showCloseButton={false} className="max-w-[calc(100vw-2rem)] p-2 sm:max-w-4xl">
          <DialogTitle className="sr-only">Imagem ampliada</DialogTitle>
          {shown !== null && (
            // eslint-disable-next-line @next/next/no-img-element -- an inline data URL, nothing to optimize
            <img
              src={source(images[shown])}
              alt={`Imagem ${shown + 1}`}
              className="max-h-[80vh] w-full rounded-md object-contain"
            />
          )}
          {/* Its own backdrop keeps the X visible over a dark or busy image. */}
          <DialogClose asChild>
            <Button
              variant="ghost"
              size="icon"
              aria-label="Fechar"
              className="absolute top-2 right-2 size-11 rounded-full bg-background/80 text-foreground backdrop-blur-sm hover:bg-background"
            >
              <XIcon />
            </Button>
          </DialogClose>
        </DialogContent>
      </Dialog>
    </>
  )
}
