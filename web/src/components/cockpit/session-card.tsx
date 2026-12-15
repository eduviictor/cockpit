"use client"

import { cn } from "cn"
import { toast } from "sonner"

import { Button } from "@/components/ui/button"
import { api, folderName, PLAN_TOOL, type Session } from "@/lib/api"

import { HandoffBlock, shownHandoff } from "./handoff"
import { PermissionActions } from "./permission-actions"
import { AccountTag, backgroundText, markStatus, needsYou, StatusMark, stalledFor, Waited } from "./status"

export function SessionCard({
  session,
  now,
  onOpen,
  onChange,
}: {
  session: Session
  now: number
  onOpen: (id: string) => void
  onChange: (session: Session) => void
}) {
  const waiting = needsYou(session)
  const crashed = session.status === "crashed"
  const handoff = shownHandoff(session)

  async function resume() {
    try {
      onChange(await api.resume(session.id))
    } catch {
      toast.error("Não deu para retomar a sessão. Tente de novo.")
    }
  }

  const stalled = stalledFor(session, now)

  return (
    <article
      className={cn(
        "space-y-3 rounded-lg border bg-card p-4",
        waiting && "border-warning/60",
        crashed && "border-destructive/50",
      )}
    >
      <button
        type="button"
        onClick={() => onOpen(session.id)}
        className="block w-full space-y-1.5 text-left"
        aria-label={`Abrir conversa: ${session.title}`}
      >
        <span className="flex items-center gap-2">
          <StatusMark status={markStatus(session)} seen={session.seen} />
          <span className="min-w-0 flex-1 truncate font-medium">{session.title}</span>
          {session.waiting_since && (waiting || crashed) && <Waited since={session.waiting_since} now={now} />}
        </span>
        <span className="flex flex-wrap items-center gap-x-3 gap-y-1">
          <span className="truncate font-mono text-xs text-muted-foreground">{folderName(session.cwd)}</span>
          <AccountTag account={session.account} />
          {session.archived && <span className="text-xs text-muted-foreground">Arquivada</span>}
        </span>
        {/* Already read: the verdict stays in the conversation, the card stays quiet. */}
        {handoff && !session.seen ? (
          <HandoffBlock handoff={handoff} />
        ) : session.pending?.questions.length ? (
          <span className="block space-y-1 rounded-md bg-warning/10 px-2 py-1.5 text-sm">
            <span className="line-clamp-2">{session.pending.summary}</span>
            {session.pending.questions.length > 1 && (
              <span className="block text-xs text-muted-foreground">
                +{session.pending.questions.length - 1}{" "}
                {session.pending.questions.length > 2 ? "perguntas" : "pergunta"}
              </span>
            )}
          </span>
        ) : session.pending ? (
          <span
            className={cn(
              "block truncate rounded-md px-2 py-1.5 font-mono text-xs",
              session.pending.dangerous ? "bg-destructive/10 text-destructive" : "bg-warning/10",
            )}
          >
            {session.pending.tool === PLAN_TOOL ? "Plano pronto para aprovar" : session.pending.summary}
          </span>
        ) : stalled !== null ? (
          <span className="block space-y-0.5 rounded-md bg-warning/10 px-2 py-1.5 text-sm">
            <span className="block font-medium text-warning-foreground">
              {/* Breaks before "há", never leaving "min" alone on a narrow column. */}
              Sem novidade <span className="whitespace-nowrap">há {stalled} min</span>
            </span>
            <span className="block truncate text-muted-foreground">{session.last_activity}</span>
          </span>
        ) : (
          <span className={cn("block truncate text-sm text-muted-foreground", crashed && "text-destructive")}>
            {backgroundText(session) ?? (session.last_activity || "Começando…")}
          </span>
        )}
      </button>
      {session.pending?.questions.length ? (
        <Button className="w-full" onClick={() => onOpen(session.id)}>
          Responder
        </Button>
      ) : (
        session.pending && <PermissionActions key={session.pending.id} session={session} onChange={onChange} />
      )}
      {(session.status === "paused" || crashed) && (
        <Button variant="outline" className="w-full" onClick={resume}>
          Retomar
        </Button>
      )}
    </article>
  )
}
