"use client"

import { cn } from "cn"
import { CircleCheckIcon, ExternalLinkIcon, FolderIcon, LoaderCircleIcon, XIcon } from "lucide-react"
import { useEffect, useState } from "react"

import { EmptyState, ErrorState } from "@/components/app/states"
import { Button } from "@/components/ui/button"
import { Sheet, SheetClose, SheetContent, SheetDescription, SheetHeader, SheetTitle } from "@/components/ui/sheet"
import { Skeleton } from "@/components/ui/skeleton"
import { api, type Changes, type FileChange, type PullRequest } from "@/lib/api"

type State = { status: "loading" } | { status: "error" } | { status: "ready"; changes: Changes }

const changeLabel: Record<FileChange, string> = {
  modified: "Alterado",
  added: "Novo",
  deleted: "Apagado",
  renamed: "Renomeado",
  untracked: "Novo, fora do git",
}

export function ChangesSheet({
  sessionId,
  open,
  onOpenChange,
}: {
  sessionId: string
  open: boolean
  onOpenChange: (open: boolean) => void
}) {
  const [state, setState] = useState<State>({ status: "loading" })
  const [attempt, setAttempt] = useState(0)
  // Each opening reads the folder again: it changes while the session works.
  const [wasOpen, setWasOpen] = useState(open)
  if (open !== wasOpen) {
    setWasOpen(open)
    if (open) setState({ status: "loading" })
  }

  useEffect(() => {
    if (!open) return
    let live = true
    api.changes(sessionId).then(
      (changes) => live && setState({ status: "ready", changes }),
      () => live && setState({ status: "error" }),
    )
    return () => {
      live = false
    }
  }, [open, sessionId, attempt])

  function retry() {
    setState({ status: "loading" })
    setAttempt((n) => n + 1)
  }

  const branch = state.status === "ready" ? state.changes.branch : null

  return (
    <Sheet open={open} onOpenChange={onOpenChange}>
      <SheetContent showCloseButton={false} className="gap-0 data-[side=right]:w-full data-[side=right]:sm:max-w-md">
        <div className="flex items-start gap-2 border-b pr-2">
          <SheetHeader className="min-w-0 flex-1">
            <SheetTitle>Mudanças</SheetTitle>
            <SheetDescription className={cn("truncate", branch && "font-mono text-xs")}>
              {branch ?? "O que mudou na pasta"}
            </SheetDescription>
          </SheetHeader>
          <SheetClose asChild>
            <Button variant="ghost" size="icon" className="mt-2 size-11 shrink-0" aria-label="Fechar">
              <XIcon />
            </Button>
          </SheetClose>
        </div>
        <div className="min-h-0 flex-1 overflow-y-auto p-4">
          {state.status === "loading" && (
            <div aria-busy className="space-y-2">
              <Skeleton className="h-12 w-full" />
              <Skeleton className="h-10 w-full" />
              <Skeleton className="h-10 w-full" />
            </div>
          )}
          {state.status === "error" && (
            <ErrorState
              title="Não deu para ler as mudanças"
              description="O git não respondeu nesta pasta."
              onRetry={retry}
            />
          )}
          {state.status === "ready" && <ChangesBody changes={state.changes} />}
        </div>
      </SheetContent>
    </Sheet>
  )
}

function ChangesBody({ changes }: { changes: Changes }) {
  if (!changes.repo)
    return <EmptyState icon={FolderIcon} title="Sem git aqui" description="Esta pasta não é um repositório git." />
  return (
    <div className="space-y-4">
      {changes.pr && <PrRow pr={changes.pr} />}
      {changes.files.length === 0 ? (
        <EmptyState icon={CircleCheckIcon} title="Tudo commitado" description="Nada mudou desde o último commit." />
      ) : (
        <ul aria-label="Arquivos alterados" className="divide-y rounded-md border bg-card">
          {changes.files.map((file) => (
            <li key={file.path} className="flex min-h-11 items-center gap-3 px-3 py-2">
              <span className="min-w-0 flex-1">
                <span className="block truncate text-left font-mono text-xs [direction:rtl]" title={file.path}>
                  {/* rtl keeps the file name visible when a long path has to be cut. */}
                  <bdi>{file.path}</bdi>
                </span>
                <span className="block text-xs text-muted-foreground">{changeLabel[file.change]}</span>
              </span>
              {(file.added || file.removed) && (
                <span className="shrink-0 space-x-1 text-xs tabular-nums">
                  {file.added ? <span className="text-success">+{file.added}</span> : null}
                  {file.removed ? <span className="text-destructive">−{file.removed}</span> : null}
                </span>
              )}
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}

const checksText = { pass: "CI passou", fail: "CI falhou", pending: "CI rodando" } as const

export function ChecksText({ checks, className }: { checks: NonNullable<PullRequest["checks"]>; className?: string }) {
  return (
    <span
      className={cn(
        "inline-flex items-center gap-1.5 text-xs",
        checks === "pass" && "text-success",
        checks === "fail" && "text-destructive",
        checks === "pending" && "text-muted-foreground",
        className,
      )}
    >
      {checks === "pending" ? (
        <LoaderCircleIcon aria-hidden className="size-3 animate-spin" />
      ) : (
        <span
          aria-hidden
          className={cn("size-1.5 rounded-full", checks === "pass" ? "bg-success" : "bg-destructive")}
        />
      )}
      {checksText[checks]}
    </span>
  )
}

function PrRow({ pr }: { pr: PullRequest }) {
  return (
    <a
      href={pr.url}
      target="_blank"
      rel="noreferrer"
      className="flex min-h-12 items-center gap-3 rounded-md border bg-card px-3 py-2 hover:bg-accent"
    >
      <span className="min-w-0 flex-1">
        <span className="block text-sm font-medium">PR #{pr.number}</span>
        {pr.checks && <ChecksText checks={pr.checks} />}
      </span>
      <ExternalLinkIcon aria-hidden className="size-4 text-muted-foreground" />
    </a>
  )
}
