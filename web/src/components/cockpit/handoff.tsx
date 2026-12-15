import { cn } from "cn"

import type { Handoff, Session } from "@/lib/api"

// Only a session waiting for you, with no permission pending and a clear verdict, shows it.
export function shownHandoff(session: Session): Handoff | null {
  const handoff = session.handoff
  if (session.status !== "waiting" || session.pending || !handoff || handoff.ready === null) return null
  return handoff
}

export function verdict(handoff: Handoff): string {
  if (handoff.ready) return "Pronto"
  return handoff.note ? `Falta: ${handoff.note}` : "Não está pronto"
}

export const verdictText = (handoff: Handoff) => (handoff.ready ? "text-success" : "text-warning-foreground")

export function HandoffBlock({ handoff }: { handoff: Handoff }) {
  const [first, ...rest] = handoff.todo
  return (
    <span
      className={cn(
        "block space-y-1 rounded-md px-2 py-1.5 text-sm",
        handoff.ready ? "bg-success/10" : "bg-warning/10",
      )}
    >
      <span className="flex items-start gap-2">
        <span
          aria-hidden
          className={cn("mt-1.5 size-2 shrink-0 rounded-full", handoff.ready ? "bg-success" : "bg-warning")}
        />
        <span className={cn("line-clamp-2 min-w-0 font-medium", verdictText(handoff))}>{verdict(handoff)}</span>
      </span>
      {first && (
        <span className="flex items-end gap-1.5">
          <span className="line-clamp-2 min-w-0">Você: {first}</span>
          {rest.length > 0 && <span className="shrink-0 text-muted-foreground tabular-nums">+{rest.length}</span>}
        </span>
      )}
    </span>
  )
}
