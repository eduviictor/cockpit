"use client"

import { cn } from "cn"
import { SearchIcon, TerminalIcon } from "lucide-react"
import { useRouter } from "next/navigation"
import { useState } from "react"
import { toast } from "sonner"

import { EmptyState, ErrorState } from "@/components/app/states"
import { Input } from "@/components/ui/input"
import { Skeleton } from "@/components/ui/skeleton"
import { useNow, useSessions } from "@/hooks/use-sessions"
import { accountLabel, api, folderName, matchesSearch, type Session } from "@/lib/api"
import { formatAgo } from "@/lib/format"

import { AppShell } from "./app-shell"
import { columns } from "./cockpit"
import { shownHandoff } from "./handoff"
import { archiveSession } from "./session-actions"
import { activityText, groupByFolder } from "./sessions-sidebar"
import { markStatus, needsYou, stalledFor, StatusMark } from "./status"
import { SwipeRow } from "./swipe-row"
import { TabScreen } from "./tab-page"

const filters = [
  { label: "Todas", pick: () => true },
  { label: "Esperando", pick: columns[0].pick },
  { label: "Rodando", pick: columns[1].pick },
  { label: "Paradas", pick: columns[2].pick },
]

const action = "grid flex-1 place-items-center text-sm font-semibold text-background"

function Row({ session, now }: { session: Session; now: number }) {
  const waiting = needsYou(session)
  return (
    <div className={cn("flex items-center gap-3 px-1 py-3", waiting && "bg-warning/10")}>
      <span aria-hidden className="flex w-4 shrink-0 justify-center">
        {session.live_in_terminal ? (
          <TerminalIcon className="size-3.5 text-muted-foreground" />
        ) : (
          <StatusMark status={markStatus(session)} seen={session.seen} />
        )}
      </span>
      <span className="flex min-w-0 flex-1 flex-col">
        <span className={cn("truncate", (waiting || session.status === "crashed") && "font-semibold")}>
          {session.title}
        </span>
        <span className="truncate text-xs text-muted-foreground">
          {activityText(session, shownHandoff(session), stalledFor(session, now))}
        </span>
      </span>
      <span className="text-xs whitespace-nowrap text-muted-foreground tabular-nums">
        {formatAgo(session.updated_at, now)}
      </span>
    </div>
  )
}

export function SessionsPage() {
  const { state, reload, apply } = useSessions()
  const now = useNow()
  const router = useRouter()
  const [query, setQuery] = useState("")
  const [filter, setFilter] = useState(0)
  const sessions = state.status === "ready" ? state.sessions : []
  const open = (id: string) => router.push(`/sessoes/${id}`)
  const shown = sessions
    .filter((s) => !s.archived && filters[filter].pick(s) && (!query.trim() || matchesSearch(s, query)))
    .sort((a, b) => b.updated_at.localeCompare(a.updated_at))

  async function change(run: Promise<Session>, done: string, fallback: string) {
    try {
      apply(await run)
      toast.success(done)
    } catch {
      toast.error(fallback)
    }
  }

  const pause = (s: Session) =>
    s.status === "paused"
      ? change(api.resume(s.id), "Sessão retomada", "Não deu para retomar a sessão. Tente de novo.")
      : change(api.pause(s.id), "Sessão pausada", "Não deu para pausar a sessão. Tente de novo.")

  const pinned = shown.filter((s) => s.pinned)
  const archive = (s: Session, archived: boolean) => archiveSession(s.id, archived, apply)

  return (
    <AppShell sessions={sessions} onChange={apply}>
      <TabScreen title="Sessões">
        <div className="space-y-3">
          <div className="relative">
            <SearchIcon
              aria-hidden
              className="pointer-events-none absolute top-1/2 left-3 size-4 -translate-y-1/2 text-muted-foreground"
            />
            <Input
              type="search"
              aria-label="Buscar sessões"
              placeholder="Buscar por título, pasta ou atividade"
              value={query}
              onChange={(event) => setQuery(event.target.value)}
              className="h-11 pl-9 text-base md:text-sm"
            />
          </div>
          <div role="group" aria-label="Filtrar por estado" className="grid grid-cols-4 gap-1 rounded-xl bg-muted p-1">
            {filters.map((item, index) => (
              <button
                key={item.label}
                type="button"
                aria-pressed={filter === index}
                onClick={() => setFilter(index)}
                className={cn(
                  "min-h-11 rounded-lg text-sm text-muted-foreground",
                  filter === index && "bg-card font-semibold text-foreground shadow-xs",
                )}
              >
                {item.label}
              </button>
            ))}
          </div>
        </div>
        {state.status === "loading" && <Skeleton aria-busy className="h-64 w-full" />}
        {state.status === "error" && (
          <ErrorState
            title="Não deu para falar com o cockpit"
            description="O servidor local não respondeu. Suba com make dev na pasta do projeto."
            onRetry={reload}
          />
        )}
        {state.status === "ready" && shown.length === 0 && (
          <EmptyState
            icon={SearchIcon}
            title="Nenhuma sessão aqui"
            description="Troque o filtro ou limpe a busca para ver as outras."
          />
        )}
        {[
          ...(pinned.length > 0 ? [{ key: "pinned", title: "Fixadas", account: null, items: pinned }] : []),
          ...groupByFolder(shown.filter((s) => !s.pinned)).map(([cwd, items]) => ({
            key: cwd,
            title: folderName(cwd),
            account: accountLabel[items[0].account],
            items,
          })),
        ].map(({ key, title, account, items }) => (
          <section key={key} aria-label={title}>
            <h2 className="flex items-baseline gap-2 pb-1 text-xs font-medium text-muted-foreground">
              <span className={cn("truncate", account && "font-mono")}>{title}</span>
              {account && <span className="ml-auto shrink-0">{account}</span>}
            </h2>
            {items.map((session) => (
              <SwipeRow
                key={session.id}
                label={`Abrir conversa: ${session.title}`}
                onOpen={() => open(session.id)}
                actions={
                  <>
                    <button
                      type="button"
                      className={cn(action, "bg-muted-foreground")}
                      onClick={() => void pause(session)}
                    >
                      {session.status === "paused" ? "Retomar" : "Pausar"}
                    </button>
                    <button
                      type="button"
                      className={cn(action, "bg-destructive")}
                      onClick={() => void archive(session, true)}
                    >
                      Arquivar
                    </button>
                  </>
                }
              >
                <Row session={session} now={now} />
              </SwipeRow>
            ))}
          </section>
        ))}
      </TabScreen>
    </AppShell>
  )
}
