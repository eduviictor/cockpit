"use client"

import { ArchiveIcon, ArchiveRestoreIcon, EllipsisIcon, GitCompareArrowsIcon, PencilIcon } from "lucide-react"
import { useState } from "react"
import { toast } from "sonner"

import { Button } from "@/components/ui/button"
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog"
import { DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuTrigger } from "@/components/ui/dropdown-menu"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import { api, ApiError, type Session } from "@/lib/api"

import { ChangesSheet } from "./changes-sheet"
import { liveHint } from "./status"

const TITLE_LIMIT = 60
const item = "min-h-11 gap-3 px-3"

function failure(error: unknown, fallback: string) {
  toast.error(error instanceof ApiError && error.code === "live_in_terminal" ? liveHint : fallback)
}

export function SessionMenu({ session, onChange }: { session: Session; onChange: (session: Session) => void }) {
  const [changes, setChanges] = useState(false)
  const [renaming, setRenaming] = useState(false)

  async function archive(archived: boolean) {
    try {
      onChange(await api.archive(session.id, archived))
      if (archived)
        toast.success("Sessão arquivada", {
          description: "Ela sai do painel até você retomar.",
          action: { label: "Desfazer", onClick: () => void archive(false) },
        })
      else toast.success("Sessão de volta ao painel")
    } catch (error) {
      failure(error, archived ? "Não deu para arquivar. Tente de novo." : "Não deu para desarquivar. Tente de novo.")
    }
  }

  return (
    <>
      <DropdownMenu>
        <DropdownMenuTrigger asChild>
          <Button variant="ghost" size="icon" className="size-11 shrink-0" aria-label="Mais ações">
            <EllipsisIcon />
          </Button>
        </DropdownMenuTrigger>
        <DropdownMenuContent align="end" className="min-w-52">
          <DropdownMenuItem className={item} onSelect={() => setChanges(true)}>
            <GitCompareArrowsIcon />
            Ver mudanças
          </DropdownMenuItem>
          <DropdownMenuItem className={item} onSelect={() => setRenaming(true)}>
            <PencilIcon />
            Renomear
          </DropdownMenuItem>
          {session.archived ? (
            <DropdownMenuItem className={item} onSelect={() => void archive(false)}>
              <ArchiveRestoreIcon />
              Desarquivar
            </DropdownMenuItem>
          ) : (
            <DropdownMenuItem className={item} onSelect={() => void archive(true)}>
              <ArchiveIcon />
              Arquivar
            </DropdownMenuItem>
          )}
        </DropdownMenuContent>
      </DropdownMenu>
      <ChangesSheet sessionId={session.id} open={changes} onOpenChange={setChanges} />
      {renaming && <RenameDialog session={session} onClose={() => setRenaming(false)} onChange={onChange} />}
    </>
  )
}

function RenameDialog({
  session,
  onClose,
  onChange,
}: {
  session: Session
  onClose: () => void
  onChange: (session: Session) => void
}) {
  const [title, setTitle] = useState(session.title)
  const [busy, setBusy] = useState(false)
  const clean = title.trim()

  async function save() {
    setBusy(true)
    try {
      onChange(await api.rename(session.id, clean))
      toast.success("Nome salvo")
      onClose()
    } catch (error) {
      failure(error, "Não deu para salvar o nome. Tente de novo.")
    } finally {
      setBusy(false)
    }
  }

  return (
    <Dialog open onOpenChange={(open) => !open && onClose()}>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>Renomear sessão</DialogTitle>
          <DialogDescription>O nome aparece no painel e no menu.</DialogDescription>
        </DialogHeader>
        <form
          id="rename"
          className="space-y-1.5"
          onSubmit={(event) => {
            event.preventDefault()
            void save()
          }}
        >
          <Label htmlFor="title">Nome</Label>
          <Input
            id="title"
            value={title}
            maxLength={TITLE_LIMIT}
            autoFocus
            onChange={(event) => setTitle(event.target.value)}
            className="text-base md:text-sm"
          />
        </form>
        <DialogFooter>
          <Button variant="outline" onClick={onClose}>
            Cancelar
          </Button>
          <Button type="submit" form="rename" disabled={busy || !clean || clean === session.title}>
            Salvar nome
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}
