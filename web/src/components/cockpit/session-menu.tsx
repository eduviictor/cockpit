"use client"

import { cn } from "cn"
import {
  ArchiveIcon,
  ArchiveRestoreIcon,
  EllipsisIcon,
  GitCompareArrowsIcon,
  type LucideIcon,
  PauseIcon,
  PencilIcon,
  PinIcon,
  PinOffIcon,
  PlayIcon,
  Trash2Icon,
} from "lucide-react"
import { useRouter } from "next/navigation"
import { useState } from "react"
import { toast } from "sonner"

import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
} from "@/components/ui/alert-dialog"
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
import { Sheet, SheetContent, SheetDescription, SheetHeader, SheetTitle } from "@/components/ui/sheet"
import { useIsMobile } from "@/hooks/use-mobile"
import { api, type Session } from "@/lib/api"

import { ChangesSheet } from "./changes-sheet"
import { efforts, models, modes, useSettingChanges } from "./session-settings"
import { archiveSession, deleteSession, failure, pinSession } from "./session-actions"

const TITLE_LIMIT = 60
const item = "min-h-11 gap-3 px-3"

function Segmented({
  label,
  options,
  value,
  hint,
  onSelect,
}: {
  label: string
  options: { value: string; label: string; short?: string }[]
  value: string
  hint?: string
  onSelect: (value: string) => void
}) {
  return (
    <div className="space-y-1.5">
      <p className="text-sm text-muted-foreground">{label}</p>
      <div
        role="radiogroup"
        aria-label={label}
        className={cn(
          "grid gap-0.5 rounded-xl bg-muted p-0.5",
          options.length > 4 ? "grid-cols-3" : "auto-cols-fr grid-flow-col",
        )}
      >
        {options.map((option) => (
          <button
            key={option.value}
            type="button"
            role="radio"
            aria-label={option.label}
            aria-checked={value === option.value}
            onClick={() => onSelect(option.value)}
            className={cn(
              "min-h-11 rounded-lg px-1 text-sm text-muted-foreground",
              value === option.value && "bg-card font-semibold text-foreground shadow-xs",
            )}
          >
            {option.short ?? option.label}
          </button>
        ))}
      </div>
      {hint && <p className="text-xs text-muted-foreground">{hint}</p>}
    </div>
  )
}

function SheetAction({
  icon: Icon,
  danger,
  onClick,
  children,
}: {
  icon: LucideIcon
  danger?: boolean
  onClick: () => void
  children: React.ReactNode
}) {
  return (
    <button
      type="button"
      onClick={onClick}
      className={cn("flex min-h-12 w-full items-center gap-3 rounded-lg px-2 text-base", danger && "text-destructive")}
    >
      <Icon aria-hidden className="size-5" />
      {children}
    </button>
  )
}

export function SessionMenu({
  session,
  onChange,
  pause,
}: {
  session: Session
  onChange: (session: Session) => void
  pause?: { running: boolean; busy: boolean; onToggle: () => void }
}) {
  const [changes, setChanges] = useState(false)
  const [renaming, setRenaming] = useState(false)
  const [sheet, setSheet] = useState(false)
  const mobile = useIsMobile()

  const auto = session.permission_mode === "auto"
  const { mode, changeMode, changeModel, changeEffort } = useSettingChanges(session, onChange)

  const [deleting, setDeleting] = useState(false)
  const router = useRouter()
  // An open one is paused first by the server; one open in the terminal is the terminal's.
  const deletable = !session.live_in_terminal
  const archive = (archived: boolean) => archiveSession(session.id, archived, onChange)
  const pin = () => pinSession(session.id, !session.pinned, onChange)

  const isolated = session.cwd.includes("/.claude/worktrees/")
  const confirm = (
    <AlertDialog open={deleting} onOpenChange={setDeleting}>
      <AlertDialogContent>
        <AlertDialogHeader>
          <AlertDialogTitle>Apagar “{session.title}”?</AlertDialogTitle>
          <AlertDialogDescription>
            {session.status === "running" && "O que ela está fazendo agora para. "}A conversa e os anexos somem do
            cockpit e do Claude Code. Não dá para desfazer.
            {isolated && " A cópia isolada fica na pasta dela; apague pelo git quando quiser."}
          </AlertDialogDescription>
        </AlertDialogHeader>
        <AlertDialogFooter>
          <AlertDialogCancel className="min-h-11">Cancelar</AlertDialogCancel>
          <AlertDialogAction
            variant="destructive"
            className="min-h-11"
            onClick={() => void deleteSession(session.id).then((gone) => gone && router.push("/"))}
          >
            Apagar sessão
          </AlertDialogAction>
        </AlertDialogFooter>
      </AlertDialogContent>
    </AlertDialog>
  )

  function pick(action: () => void) {
    setSheet(false)
    action()
  }

  const trigger = (
    <Button variant="ghost" size="icon" className="size-11 shrink-0" aria-label="Mais ações">
      <EllipsisIcon />
    </Button>
  )

  if (mobile)
    return (
      <>
        <Button
          variant="ghost"
          size="icon"
          className="relative size-11 shrink-0"
          aria-label={auto ? "Mais ações (modo Auto ativo)" : "Mais ações"}
          onClick={() => setSheet(true)}
        >
          <EllipsisIcon />
          {auto && <span aria-hidden className="absolute top-1.5 right-1.5 size-2 rounded-full bg-warning" />}
        </Button>
        <Sheet open={sheet} onOpenChange={setSheet}>
          <SheetContent
            side="bottom"
            showCloseButton={false}
            className="max-h-[calc(100dvh-2rem)] gap-4 overflow-y-auto rounded-t-3xl px-4 pt-2 pb-[max(1.5rem,env(safe-area-inset-bottom))]"
          >
            <div aria-hidden className="mx-auto h-1.5 w-10 shrink-0 rounded-full bg-border" />
            <SheetHeader className="p-0">
              <SheetTitle className="truncate text-lg">{session.title}</SheetTitle>
              <SheetDescription className="truncate font-mono text-xs">{session.cwd}</SheetDescription>
            </SheetHeader>
            <Segmented
              label="Modo"
              options={modes}
              value={session.permission_mode}
              hint={mode.hint}
              onSelect={(value) => void changeMode(value)}
            />
            <Segmented
              label="Modelo"
              options={models}
              value={session.model ?? "default"}
              onSelect={(value) => void changeModel(value)}
            />
            <Segmented
              label="Esforço"
              options={efforts}
              value={session.effort ?? "default"}
              onSelect={(value) => void changeEffort(value)}
            />
            <div className="divide-y">
              <SheetAction icon={GitCompareArrowsIcon} onClick={() => pick(() => setChanges(true))}>
                Ver mudanças
              </SheetAction>
              <SheetAction icon={session.pinned ? PinOffIcon : PinIcon} onClick={() => pick(() => void pin())}>
                {session.pinned ? "Desafixar" : "Fixar no topo"}
              </SheetAction>
              <SheetAction icon={PencilIcon} onClick={() => pick(() => setRenaming(true))}>
                Renomear
              </SheetAction>
              {pause && (
                <SheetAction icon={pause.running ? PauseIcon : PlayIcon} onClick={() => pick(pause.onToggle)}>
                  {pause.running ? "Pausar sessão" : "Retomar sessão"}
                </SheetAction>
              )}
              {session.archived ? (
                <SheetAction icon={ArchiveRestoreIcon} onClick={() => pick(() => void archive(false))}>
                  Desarquivar
                </SheetAction>
              ) : (
                <SheetAction icon={ArchiveIcon} onClick={() => pick(() => void archive(true))}>
                  Arquivar
                </SheetAction>
              )}
              {deletable && (
                <SheetAction icon={Trash2Icon} danger onClick={() => pick(() => setDeleting(true))}>
                  Apagar
                </SheetAction>
              )}
            </div>
          </SheetContent>
        </Sheet>
        <ChangesSheet sessionId={session.id} open={changes} onOpenChange={setChanges} />
        {renaming && <RenameDialog session={session} onClose={() => setRenaming(false)} onChange={onChange} />}
        {confirm}
      </>
    )

  return (
    <>
      <DropdownMenu>
        <DropdownMenuTrigger asChild>{trigger}</DropdownMenuTrigger>
        <DropdownMenuContent align="end" className="min-w-52">
          <DropdownMenuItem className={item} onSelect={() => setChanges(true)}>
            <GitCompareArrowsIcon />
            Ver mudanças
          </DropdownMenuItem>
          <DropdownMenuItem className={item} onSelect={() => void pin()}>
            {session.pinned ? <PinOffIcon /> : <PinIcon />}
            {session.pinned ? "Desafixar" : "Fixar no topo"}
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
          {deletable && (
            <DropdownMenuItem className={item} variant="destructive" onSelect={() => setDeleting(true)}>
              <Trash2Icon />
              Apagar
            </DropdownMenuItem>
          )}
        </DropdownMenuContent>
      </DropdownMenu>
      <ChangesSheet sessionId={session.id} open={changes} onOpenChange={setChanges} />
      {renaming && <RenameDialog session={session} onClose={() => setRenaming(false)} onChange={onChange} />}
      {confirm}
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
