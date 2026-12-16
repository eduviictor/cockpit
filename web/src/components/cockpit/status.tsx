import { cn } from "cn"
import { useEffect, useState } from "react"
import {
  ArrowDownToLineIcon,
  CircleHelpIcon,
  LoaderCircleIcon,
  PauseIcon,
  TerminalIcon,
  TriangleAlertIcon,
} from "lucide-react"

import type { Account, Session, SessionStatus } from "@/lib/api"
import { accountLabel } from "@/lib/api"
import { Button } from "@/components/ui/button"
import { useIsMobile } from "@/hooks/use-mobile"
import { useWriting } from "@/hooks/use-sessions"
import { formatCount, formatElapsed, formatWaited, minutesSince } from "@/lib/format"

export const statusLabel: Record<SessionStatus, string> = {
  waiting: "Esperando você",
  running: "Rodando",
  paused: "Pausada",
  crashed: "Caiu",
}

// Waiting on the user and not read yet: the one state that asks for attention.
export const needsYou = (session: Session) => session.status === "waiting" && !session.seen

// What the board's first column and the tab badge count: waiting on you or crashed.
export const needsAttention = (session: Session) =>
  session.origin !== "terminal" && (needsYou(session) || session.status === "crashed")

// Read and idle, but a background task still works: it shows as running until the task ends.
const inBackground = (session: Session) =>
  session.status === "waiting" && Boolean(session.seen) && session.tasks.length > 0

export const markStatus = (session: Session): SessionStatus => (inBackground(session) ? "running" : session.status)

export function backgroundText(session: Session): string | null {
  if (!inBackground(session)) return null
  const count = session.tasks.length
  return count === 1 ? "1 tarefa em segundo plano" : `${count} tarefas em segundo plano`
}

// Only amber (needs you) and red (crashed) carry color; running stays neutral with a spinner.
export function StatusMark({ status, seen, className }: { status: SessionStatus; seen?: boolean; className?: string }) {
  if (status === "waiting" && seen)
    return <span aria-hidden className={cn("size-2 shrink-0 rounded-full border border-muted-foreground", className)} />
  if (status === "waiting")
    return (
      <span
        aria-hidden
        className={cn("size-2 shrink-0 rounded-full bg-warning ring-[3px] ring-warning/25", className)}
      />
    )
  if (status === "running")
    return <LoaderCircleIcon aria-hidden className={cn("size-3.5 shrink-0 animate-spin", className)} />
  if (status === "crashed")
    return <TriangleAlertIcon aria-hidden className={cn("size-3.5 shrink-0 text-destructive", className)} />
  return <PauseIcon aria-hidden className={cn("size-3.5 shrink-0 text-muted-foreground", className)} />
}

export function AccountTag({ account }: { account: Account }) {
  return (
    <span
      className={cn(
        "inline-flex shrink-0 items-center gap-1.5 text-xs font-medium",
        account === "work" ? "text-work" : "text-personal",
      )}
    >
      <span aria-hidden className={cn("size-1.5 rounded-sm", account === "work" ? "bg-work" : "bg-personal")} />
      {accountLabel[account]}
    </span>
  )
}

// The CLI compacts on its own somewhere between 80% and 90%, losing detail; warn just before.
export const contextFull = (percent: number | null) => percent !== null && Math.round(percent) >= 85

export function ContextTag({ percent }: { percent: number | null }) {
  // Near the limit the warning below the header says it, with the way out.
  if (percent === null || contextFull(percent)) return null
  const value = Math.max(0, Math.round(percent))
  const filling = value >= 70
  return (
    <span
      aria-label={`Contexto usado: ${value}%`}
      className={cn("inline-flex shrink-0 items-center gap-1.5 text-xs tabular-nums", filling && "text-foreground")}
    >
      {filling && <span aria-hidden className="size-1.5 rounded-full bg-warning" />}
      <span aria-hidden>
        {/* The phone row has no room for the word and the bar next to the folder and account. */}
        <span className="max-sm:hidden">Contexto </span>
        {value}%
      </span>
      <span aria-hidden className="h-1 w-8 overflow-hidden rounded-full bg-muted max-sm:hidden">
        <span
          className={cn("block h-full rounded-full", filling ? "bg-warning" : "bg-muted-foreground/40")}
          style={{ width: `${value}%` }}
        />
      </span>
    </span>
  )
}

export function ContextWarning({
  percent,
  compacting,
  onCompact,
  className,
}: {
  percent: number
  compacting: boolean
  onCompact?: () => Promise<void>
  className?: string
}) {
  const [open, setOpen] = useState(false)
  const [busy, setBusy] = useState(false)
  return (
    <div className={cn("border-b bg-warning/10 px-4 py-1 text-sm text-warning-foreground", className)}>
      <div className="flex min-h-11 items-center gap-2">
        <TriangleAlertIcon aria-hidden className="size-4 shrink-0" />
        <span role="alert">Contexto em {Math.min(100, Math.round(percent))}%</span>
        <Button
          type="button"
          variant="ghost"
          size="icon"
          className="size-11"
          aria-label="O que isso quer dizer"
          aria-expanded={open}
          onClick={() => setOpen((v) => !v)}
        >
          <CircleHelpIcon />
        </Button>
        {onCompact && (
          <Button
            type="button"
            variant="outline"
            className="ml-auto h-11 border-warning/50 md:h-8"
            disabled={busy || compacting}
            onClick={async () => {
              setBusy(true)
              try {
                await onCompact()
              } finally {
                setBusy(false)
              }
            }}
          >
            {compacting ? "Compactando…" : "Compactar"}
          </Button>
        )}
      </div>
      {open && (
        <p className="pb-2">
          Perto do limite o Claude compacta sozinho e perde detalhe. Compacte agora ou comece outra sessão.
        </p>
      )}
    </div>
  )
}

export const liveHint = "Feche no terminal para continuar aqui."

export function TerminalTag({ live }: { live: boolean }) {
  return (
    <span className={cn("inline-flex items-center gap-1 text-xs", live ? "text-foreground" : "text-muted-foreground")}>
      <TerminalIcon aria-hidden className="size-3" />
      {live ? "Aberta no terminal" : "Terminal"}
    </span>
  )
}

export function Waited({ since, now, className }: { since: string; now: number; className?: string }) {
  const minutes = minutesSince(since, now)
  return (
    <span
      className={cn(
        "text-xs whitespace-nowrap tabular-nums",
        minutes < 5 && "text-muted-foreground",
        minutes >= 5 && "text-warning-foreground",
        minutes > 30 && "font-bold",
        className,
      )}
    >
      {formatWaited(since, now)}
    </span>
  )
}

export const STALL_MINUTES = 10

// Running with no new output for a while usually means stuck: a hung command or a silent wait.
export function stalledFor(session: Session, now: number): number | null {
  if (session.status !== "running" || session.pending) return null
  const minutes = Math.floor(minutesSince(session.updated_at, now))
  return minutes >= STALL_MINUTES ? minutes : null
}

export const stalledText = (minutes: number) => `Sem novidade há ${minutes} min`

// The terminal's status line: what the turn is doing, for how long, and how much it wrote.
export function TurnStatus({
  session,
  thinking,
  onBackground,
}: {
  session: Session
  // Nothing running: Claude has the results, or the message, and has not written yet.
  thinking: boolean
  onBackground?: () => Promise<void>
}) {
  const writing = useWriting(session.id).trim() !== ""
  const [now, setNow] = useState(() => Date.now())
  const [moving, setMoving] = useState(false)
  const mobile = useIsMobile()
  useEffect(() => {
    const timer = setInterval(() => setNow(Date.now()), 1000)
    return () => clearInterval(timer)
  }, [])
  return (
    <p
      aria-label="Trabalhando"
      aria-live="off"
      className="flex min-h-6 w-full min-w-0 basis-full items-center gap-2 border-b pb-2 text-xs text-muted-foreground"
    >
      <LoaderCircleIcon
        aria-hidden
        className="size-4 shrink-0 animate-spin text-foreground motion-reduce:animate-none"
      />
      <span className="min-w-0 flex-1 truncate text-sm font-medium text-foreground">
        {/* On the phone the card just above already names the action. */}
        {writing
          ? "Escrevendo…"
          : thinking || !session.last_activity
            ? "Pensando…"
            : mobile
              ? "Trabalhando"
              : session.last_activity}
      </span>
      {session.turn_started_at && (
        <span className="shrink-0 tabular-nums">{formatElapsed(session.turn_started_at, now)}</span>
      )}
      {session.turn_tokens > 0 && (
        // On the phone the background button takes the tokens' place.
        <span className={cn("shrink-0 tabular-nums", onBackground && "max-sm:hidden")}>
          ↓ {formatCount(session.turn_tokens)}
          <span className="max-sm:hidden"> tokens</span>
        </span>
      )}
      {onBackground && (
        <Button
          type="button"
          variant="outline"
          size="sm"
          className="relative h-8 shrink-0 whitespace-nowrap after:absolute after:inset-x-0 after:-inset-y-1.5"
          aria-label="Mandar o comando ao segundo plano"
          title="Mandar o comando ao segundo plano (Ctrl+B)"
          disabled={moving}
          onClick={async () => {
            setMoving(true)
            try {
              await onBackground()
            } finally {
              setMoving(false)
            }
          }}
        >
          <ArrowDownToLineIcon aria-hidden className="size-3.5" />
          Segundo plano
        </Button>
      )}
    </p>
  )
}
