"use client"

import { cn } from "cn"
import { FileIcon, XIcon } from "lucide-react"
import { toast } from "sonner"

import { Button } from "@/components/ui/button"
import type { Attachment, EntryFile } from "@/lib/api"

export const MAX_ATTACHMENTS = 5
const MAX_FILE_BYTES = 10 * 1024 * 1024
// The Claude API refuses images over 5 MB: a bigger one goes as a file Claude reads from disk.
const MAX_IMAGE_BYTES = 5 * 1024 * 1024
const IMAGE_TYPES = ["image/png", "image/jpeg", "image/gif", "image/webp"]

const sizeFormat = new Intl.NumberFormat("pt-BR", { maximumFractionDigits: 1 })

export function formatSize(bytes: number) {
  if (bytes < 1024) return `${bytes} B`
  if (bytes < 1024 * 1024) return `${sizeFormat.format(bytes / 1024)} KB`
  return `${sizeFormat.format(bytes / 1024 / 1024)} MB`
}

function read(file: File): Promise<Attachment> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader()
    reader.onload = () => {
      const url = String(reader.result)
      const image = IMAGE_TYPES.includes(file.type) && file.size < MAX_IMAGE_BYTES
      resolve({
        name: file.name,
        size: file.size,
        data: url.slice(url.indexOf(",") + 1),
        media_type: image ? file.type : null,
        preview: image ? url : null,
      })
    }
    reader.onerror = () => reject(reader.error)
    reader.readAsDataURL(file)
  })
}

// The files picked or dropped that are small enough, read; each refusal said once.
export async function readAttachments(files: Iterable<File>): Promise<Attachment[]> {
  const picked = [...files]
  for (const file of picked.filter((f) => f.size > MAX_FILE_BYTES))
    toast.error(`${file.name} passa de 10 MB. Mande um arquivo menor.`)
  try {
    return await Promise.all(picked.filter((f) => f.size <= MAX_FILE_BYTES).map(read))
  } catch {
    toast.error("Não deu para ler o arquivo. Tente de novo.")
    return []
  }
}

// Joined to what is there when the read ends, not when it began: two drops in a row both stay.
export function withAttachments(current: Attachment[], read: Attachment[]): Attachment[] {
  const room = Math.max(MAX_ATTACHMENTS - current.length, 0)
  // The id keeps a state updater run twice (Strict Mode) from saying it twice.
  if (read.length > room) toast.error(`Máximo de ${MAX_ATTACHMENTS} anexos por mensagem.`, { id: "max-attachments" })
  return [...current, ...read.slice(0, room)]
}

function FileChip({ name, size, className }: { name: string; size?: number; className?: string }) {
  // The extension says what the file is: the cut falls on the rest of the name.
  const dot = name.lastIndexOf(".")
  const [stem, extension] = dot > 0 ? [name.slice(0, dot), name.slice(dot)] : [name, ""]
  return (
    <div
      title={name}
      className={cn("flex h-16 max-w-48 items-center gap-2 rounded-md border bg-muted px-3 text-left", className)}
    >
      <FileIcon aria-hidden className="size-4 shrink-0 text-muted-foreground" />
      <div className="min-w-0">
        <p className="flex text-sm">
          <span className="truncate">{stem}</span>
          <span className="shrink-0">{extension}</span>
        </p>
        {size !== undefined && <p className="text-xs text-muted-foreground tabular-nums">{formatSize(size)}</p>}
      </div>
    </div>
  )
}

export function AttachmentList({ items, onRemove }: { items: Attachment[]; onRemove: (index: number) => void }) {
  if (items.length === 0) return null
  return (
    <>
      <ul aria-label="Anexos" className="flex w-full flex-wrap gap-x-2 gap-y-3 pt-2">
        {items.map((item, index) => (
          <li key={index} className="relative shrink-0">
            {item.preview ? (
              // eslint-disable-next-line @next/next/no-img-element -- a local data URL, nothing to optimize
              <img src={item.preview} alt={item.name} className="size-16 rounded-md border object-cover" />
            ) : (
              <FileChip name={item.name} size={item.size} />
            )}
            <Button
              type="button"
              variant="secondary"
              size="icon"
              data-hit-area="own"
              className="absolute -top-2 -right-2 size-7 rounded-full after:absolute after:-inset-2 after:content-['']"
              aria-label={`Remover ${item.name}`}
              onClick={() => onRemove(index)}
            >
              <XIcon />
            </Button>
          </li>
        ))}
      </ul>
      {items.length >= MAX_ATTACHMENTS && (
        <p className="w-full text-xs text-muted-foreground">Chegou ao máximo de {MAX_ATTACHMENTS} anexos.</p>
      )}
    </>
  )
}

export function FileChips({ files, className }: { files: EntryFile[]; className?: string }) {
  if (files.length === 0) return null
  return (
    <ul aria-label="Arquivos" className={cn("flex flex-wrap gap-2", className)}>
      {files.map((file, index) => (
        <li key={index}>
          <FileChip name={file.name} className="max-w-72" />
        </li>
      ))}
    </ul>
  )
}
