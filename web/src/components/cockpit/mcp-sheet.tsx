"use client"

import { cn } from "cn"
import {
  CircleAlertIcon,
  CircleCheckIcon,
  CircleDashedIcon,
  CircleMinusIcon,
  KeyRoundIcon,
  LoaderCircleIcon,
  type LucideIcon,
  PlugIcon,
  RotateCwIcon,
  XIcon,
} from "lucide-react"
import { useEffect, useState } from "react"
import { toast } from "sonner"

import { EmptyState, ErrorState } from "@/components/app/states"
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
import { Sheet, SheetClose, SheetContent, SheetDescription, SheetHeader, SheetTitle } from "@/components/ui/sheet"
import { Skeleton } from "@/components/ui/skeleton"
import { api, type McpServer, type McpStatus, type Session } from "@/lib/api"

type State = { status: "loading" } | { status: "error" } | { status: "ready"; servers: McpServer[] }

const statuses: Record<McpStatus, { label: string; icon: LucideIcon; className: string; order: number }> = {
  failed: { label: "Falhou", icon: CircleAlertIcon, className: "text-destructive", order: 0 },
  "needs-auth": { label: "Precisa de login", icon: KeyRoundIcon, className: "text-warning-foreground", order: 1 },
  pending: { label: "Conectando", icon: CircleDashedIcon, className: "text-warning-foreground", order: 2 },
  connected: { label: "Conectado", icon: CircleCheckIcon, className: "text-success", order: 3 },
  disabled: { label: "Desligado", icon: CircleMinusIcon, className: "text-muted-foreground", order: 4 },
}

// A new CLI on the same conversation; it cuts a running turn or a pending question, so those ask first.
export function useRestart(session: Session, onDone?: () => void) {
  const [confirming, setConfirming] = useState(false)
  const [busy, setBusy] = useState(false)

  async function run() {
    setConfirming(false)
    setBusy(true)
    try {
      await api.restart(session.id)
      toast.success("Sessão reiniciada")
      onDone?.()
    } catch {
      toast.error("Não deu para reiniciar a sessão. Tente de novo.")
    } finally {
      setBusy(false)
    }
  }

  function start() {
    if (busy) return
    if (session.status === "running" || session.pending) setConfirming(true)
    else void run()
  }

  const dialog = (
    <AlertDialog open={confirming} onOpenChange={setConfirming}>
      <AlertDialogContent>
        <AlertDialogHeader>
          <AlertDialogTitle>Reiniciar agora?</AlertDialogTitle>
          <AlertDialogDescription>
            O que está em andamento será interrompido. A conversa continua.
          </AlertDialogDescription>
        </AlertDialogHeader>
        <AlertDialogFooter>
          <AlertDialogCancel className="min-h-11">Cancelar</AlertDialogCancel>
          <AlertDialogAction className="min-h-11" onClick={() => void run()}>
            Reiniciar
          </AlertDialogAction>
        </AlertDialogFooter>
      </AlertDialogContent>
    </AlertDialog>
  )
  return { start, busy, dialog }
}

export function McpSheet({
  session,
  open,
  onOpenChange,
}: {
  session: Session
  open: boolean
  onOpenChange: (open: boolean) => void
}) {
  const [state, setState] = useState<State>({ status: "loading" })
  const [attempt, setAttempt] = useState(0)
  const [wasOpen, setWasOpen] = useState(open)
  if (open !== wasOpen) {
    setWasOpen(open)
    if (open) setState({ status: "loading" })
  }
  const restart = useRestart(session, () => onOpenChange(false))

  useEffect(() => {
    if (!open) return
    let live = true
    api.mcpServers(session.id).then(
      (servers) => live && setState({ status: "ready", servers }),
      () => live && setState({ status: "error" }),
    )
    return () => {
      live = false
    }
  }, [open, session.id, attempt])

  function retry() {
    setState({ status: "loading" })
    setAttempt((n) => n + 1)
  }

  return (
    <Sheet open={open} onOpenChange={onOpenChange}>
      <SheetContent showCloseButton={false} className="gap-0 data-[side=right]:w-full data-[side=right]:sm:max-w-md">
        <div className="flex items-start gap-2 border-b pr-2">
          <SheetHeader className="min-w-0 flex-1">
            <SheetTitle>Servidores MCP</SheetTitle>
            <SheetDescription className="truncate">{session.title}</SheetDescription>
          </SheetHeader>
          <SheetClose asChild>
            <Button variant="ghost" size="icon" className="mt-2 size-11 shrink-0" aria-label="Fechar">
              <XIcon />
            </Button>
          </SheetClose>
        </div>
        <div className="min-h-0 flex-1 overflow-y-auto p-4">
          {state.status === "loading" && (
            <div aria-busy aria-label="Carregando" className="space-y-2">
              <Skeleton className="h-12 w-full" />
              <Skeleton className="h-12 w-full" />
              <Skeleton className="h-12 w-full" />
            </div>
          )}
          {state.status === "error" && (
            <ErrorState title="Não deu para ler os MCPs" description="A sessão não respondeu." onRetry={retry} />
          )}
          {state.status === "ready" && <McpList servers={state.servers} />}
        </div>
        {/* Second way to restart, on purpose: seeing a server fail is when the user wants it. */}
        <div className="border-t p-4">
          <Button className="min-h-11 w-full" disabled={restart.busy} onClick={restart.start}>
            {restart.busy ? <LoaderCircleIcon className="animate-spin" aria-hidden /> : <RotateCwIcon aria-hidden />}
            Reiniciar sessão
          </Button>
        </div>
        {restart.dialog}
      </SheetContent>
    </Sheet>
  )
}

function McpList({ servers }: { servers: McpServer[] }) {
  if (servers.length === 0)
    return (
      <EmptyState
        icon={PlugIcon}
        title="Nenhum MCP nesta sessão"
        description="Nenhum servidor configurado nesta pasta."
      />
    )
  const sorted = [...servers].sort(
    (a, b) => statuses[a.status].order - statuses[b.status].order || a.name.localeCompare(b.name),
  )
  return (
    <ul aria-label="Servidores MCP" className="divide-y rounded-md border bg-card">
      {sorted.map((server) => {
        const status = statuses[server.status]
        const Icon = status.icon
        return (
          <li key={server.name} className="flex min-h-11 items-start gap-3 px-3 py-2">
            <span className="min-w-0 flex-1">
              <span className="block truncate font-mono text-sm">{server.name}</span>
              {server.status === "needs-auth" && (
                <span className="block text-xs text-muted-foreground">Faça login pelo terminal</span>
              )}
              {server.error && (
                <span className="line-clamp-2 text-xs break-words text-muted-foreground">{server.error}</span>
              )}
            </span>
            <span
              className={cn("flex shrink-0 items-center gap-1 text-xs font-medium whitespace-nowrap", status.className)}
            >
              <Icon className="size-3.5" aria-hidden />
              {status.label}
            </span>
          </li>
        )
      })}
    </ul>
  )
}
