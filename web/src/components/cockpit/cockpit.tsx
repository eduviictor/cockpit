"use client"

import { cn } from "cn"
import { ChevronRightIcon, PlusIcon, SearchIcon, TerminalSquareIcon, XIcon } from "lucide-react"
import { useRouter } from "next/navigation"
import { useState } from "react"

import { BrandMark } from "@/components/brand-mark"
import { EmptyState, ErrorState } from "@/components/app/states"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { Skeleton } from "@/components/ui/skeleton"
import { useNow, useSessions } from "@/hooks/use-sessions"
import { matchesSearch, type Session } from "@/lib/api"

import { AppShell } from "./app-shell"
import { PlanUsageStrip } from "./plan-usage"
import { SessionCard } from "./session-card"
import { markStatus, needsAttention } from "./status"
import { TerminalColumn } from "./terminal-column"

const ours = (s: Session) => s.origin !== "terminal"
export const columns = [
  {
    key: "waiting",
    title: "Esperando você",
    short: "Esperando",
    empty: "Nada esperando você.",
    pick: needsAttention,
  },
  {
    key: "running",
    title: "Rodando",
    short: "Rodando",
    empty: "Nenhuma sessão rodando.",
    pick: (s: Session) => markStatus(s) === "running",
  },
  {
    key: "paused",
    // Done for now: read and waiting for a next ask, or paused.
    title: "Paradas",
    short: "Paradas",
    empty: "Nenhuma parada.",
    pick: (s: Session) => ours(s) && markStatus(s) !== "running" && (s.seen || s.status === "paused"),
  },
  {
    key: "terminal",
    title: "No terminal",
    short: "Terminal",
    empty: "",
    pick: (s: Session) => !ours(s),
  },
] as const

function Board({
  sessions,
  now,
  onOpen,
  onChange,
  search,
  results,
}: {
  sessions: Session[]
  now: number
  onOpen: (id: string) => void
  onChange: (session: Session) => void
  search: React.ReactNode
  results: React.ReactNode
}) {
  const shown = sessions.filter((s) => !s.archived)
  const archived = sessions.filter((s) => s.archived)
  const counts = columns.map((column) => shown.filter(column.pick))
  const waiting = counts[0].length
  const openInTerminal = counts[3].filter((s) => s.live_in_terminal).length
  return (
    <>
      <section aria-label="Resumo" className="grid grid-cols-4 gap-px overflow-hidden rounded-lg border bg-border">
        {columns.map((column, index) => (
          <div key={column.key} className="relative bg-card">
            {/* On the phone the number sits over its label, in one low row. */}
            <div
              className={cn(
                "flex h-full flex-col p-5 max-md:flex-col-reverse max-md:justify-end max-md:px-2.5 max-md:py-2",
                index === 0 && waiting > 0 && "bg-warning/10",
              )}
            >
              <p className="text-sm text-muted-foreground max-md:truncate max-md:text-xs">
                <span className="md:hidden">{column.short}</span>
                <span className="max-md:hidden">
                  {column.key === "terminal" ? "Abertas no terminal" : column.title}
                </span>
              </p>
              <p
                className={cn(
                  "font-heading tabular-nums",
                  "max-md:text-2xl",
                  index === 0 ? "text-6xl" : "text-4xl",
                  index === 0 && waiting > 0 && "text-warning-foreground",
                  column.key === "terminal" && openInTerminal === 0 && "text-muted-foreground",
                )}
              >
                {column.key === "terminal" ? openInTerminal : counts[index].length}
              </p>
              {column.key === "terminal" && (
                <p className="text-xs text-muted-foreground tabular-nums max-md:hidden">
                  {counts[index].length} recentes
                </p>
              )}
            </div>
            {!results && counts[index].length > 0 && (
              <button
                type="button"
                className="absolute inset-0 focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none focus-visible:ring-inset md:hidden"
                aria-label={`Ir para ${column.title}`}
                onClick={() => document.getElementById(`col-${column.key}`)?.scrollIntoView()}
              />
            )}
          </div>
        ))}
      </section>
      <PlanUsageStrip />
      {search}
      {results ?? (
        <>
          <div className="grid gap-6 md:grid-cols-[repeat(2,minmax(0,1fr))] xl:grid-cols-[minmax(0,1.3fr)_repeat(3,minmax(0,1fr))]">
            {columns.map((column, index) => (
              <section
                key={column.key}
                aria-labelledby={`col-${column.key}`}
                className={cn("min-w-0 space-y-3", counts[index].length === 0 && "max-md:hidden")}
              >
                <h2
                  id={`col-${column.key}`}
                  className="scroll-mt-[calc(1rem+env(safe-area-inset-top))] text-lg font-semibold"
                >
                  {column.title}
                </h2>
                {column.key === "terminal" ? (
                  <TerminalColumn sessions={counts[index]} now={now} onOpen={onOpen} onChange={onChange} />
                ) : counts[index].length === 0 ? (
                  <p className="rounded-lg border border-dashed p-4 text-sm text-muted-foreground">{column.empty}</p>
                ) : (
                  counts[index].map((session) => (
                    <SessionCard key={session.id} session={session} now={now} onOpen={onOpen} onChange={onChange} />
                  ))
                )}
              </section>
            ))}
          </div>
          <ArchivedSection sessions={archived} now={now} onOpen={onOpen} onChange={onChange} />
        </>
      )}
    </>
  )
}

function ArchivedSection({
  sessions,
  now,
  onOpen,
  onChange,
}: {
  sessions: Session[]
  now: number
  onOpen: (id: string) => void
  onChange: (session: Session) => void
}) {
  const [open, setOpen] = useState(false)
  if (sessions.length === 0) return null
  return (
    <section aria-label="Arquivadas" className="space-y-3 border-t pt-6">
      <Button variant="outline" className="h-11" aria-expanded={open} onClick={() => setOpen((v) => !v)}>
        <ChevronRightIcon className={cn("transition-transform", open && "rotate-90")} />
        Arquivadas ({sessions.length})
      </Button>
      {open && (
        <div className="grid gap-6 md:grid-cols-[repeat(2,minmax(0,1fr))] xl:grid-cols-[minmax(0,1.3fr)_repeat(3,minmax(0,1fr))]">
          {sessions.map((session) => (
            <SessionCard key={session.id} session={session} now={now} onOpen={onOpen} onChange={onChange} />
          ))}
        </div>
      )}
    </section>
  )
}

function SearchResults({
  sessions,
  query,
  now,
  onOpen,
  onChange,
  onClear,
}: {
  sessions: Session[]
  query: string
  now: number
  onOpen: (id: string) => void
  onChange: (session: Session) => void
  onClear: () => void
}) {
  if (sessions.length === 0)
    return (
      <EmptyState
        icon={SearchIcon}
        title={`Nenhuma sessão com “${query}”`}
        description="A busca olha o título, a pasta e a última atividade."
        action={
          <Button variant="outline" onClick={onClear}>
            Limpar busca
          </Button>
        }
      />
    )
  return (
    <section aria-label="Resultados da busca" className="space-y-3">
      <h2 className="text-lg font-semibold">{sessions.length === 1 ? "1 sessão" : `${sessions.length} sessões`}</h2>
      <div className="grid gap-6 md:grid-cols-2 xl:grid-cols-3">
        {sessions.map((session) => (
          <SessionCard key={session.id} session={session} now={now} onOpen={onOpen} onChange={onChange} />
        ))}
      </div>
    </section>
  )
}

function BoardSkeleton() {
  return (
    <div aria-busy className="space-y-10">
      <Skeleton className="h-28 w-full" />
      <div className="grid gap-6 md:grid-cols-[repeat(2,minmax(0,1fr))] xl:grid-cols-[minmax(0,1.3fr)_repeat(3,minmax(0,1fr))]">
        {[0, 1, 2, 3].map((key) => (
          <div key={key} className="space-y-3">
            <Skeleton className="h-6 w-32" />
            <Skeleton className="h-32 w-full" />
            <Skeleton className="h-32 w-full" />
          </div>
        ))}
      </div>
    </div>
  )
}

export function Cockpit() {
  const { state, reload, apply } = useSessions()
  const now = useNow()
  const router = useRouter()
  const [creating, setCreating] = useState(false)
  const [query, setQuery] = useState("")
  const sessions = state.status === "ready" ? state.sessions : []

  const open = (id: string) => router.push(`/sessoes/${id}`)

  return (
    <AppShell sessions={sessions} onChange={apply} creating={creating} onCreatingChange={setCreating}>
      <div className="mx-auto w-full max-w-6xl flex-1 space-y-10 px-4 py-8 max-md:space-y-4 sm:px-8">
        <header className="flex flex-wrap items-center gap-3">
          <h1 className="text-2xl font-semibold sm:text-3xl">
            {/* On the phone the tab bar already says Painel. */}
            <BrandMark className="text-[34px] leading-tight md:hidden [&_svg]:size-8" />
            <span className="max-md:hidden">Painel</span>
          </h1>
          <Button className="ml-auto max-md:hidden" size="lg" onClick={() => setCreating(true)}>
            <PlusIcon />
            Nova sessão
          </Button>
        </header>
        {state.status === "loading" && <BoardSkeleton />}
        {state.status === "error" && (
          <ErrorState
            title="Não deu para falar com o cockpit"
            description="O servidor local não respondeu. Suba com make dev na pasta do projeto."
            onRetry={reload}
          />
        )}
        {state.status === "ready" && sessions.length === 0 && (
          <EmptyState
            icon={TerminalSquareIcon}
            title="Nenhuma sessão ainda"
            description="Abra a primeira escolhendo a pasta do projeto e a conta."
            action={
              <Button variant="outline" onClick={() => setCreating(true)}>
                Abrir a primeira sessão
              </Button>
            }
          />
        )}
        {state.status === "ready" && sessions.length > 0 && (
          <Board
            sessions={sessions}
            now={now}
            onOpen={open}
            onChange={apply}
            search={
              <div className="relative max-w-md">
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
                  className="h-11 pr-11 pl-9 text-base md:text-sm [&::-webkit-search-cancel-button]:hidden"
                />
                {query && (
                  <Button
                    variant="ghost"
                    size="icon"
                    className="absolute top-0 right-0 size-11"
                    aria-label="Limpar busca"
                    onClick={() => setQuery("")}
                  >
                    <XIcon />
                  </Button>
                )}
              </div>
            }
            results={
              query.trim() ? (
                <SearchResults
                  sessions={sessions.filter((s) => matchesSearch(s, query))}
                  query={query.trim()}
                  now={now}
                  onOpen={open}
                  onChange={apply}
                  onClear={() => setQuery("")}
                />
              ) : null
            }
          />
        )}
      </div>
    </AppShell>
  )
}
