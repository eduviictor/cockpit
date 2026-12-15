"use client"

import { ChevronRightIcon, TerminalIcon } from "lucide-react"
import { useState } from "react"
import { toast } from "sonner"

import { Button } from "@/components/ui/button"
import { api, ApiError, folderName, type Session } from "@/lib/api"
import { formatAgo } from "@/lib/format"
import { cn } from "@/lib/utils"

import { AccountTag, liveHint } from "./status"

type Group = { key: string; cwd: string; account: Session["account"]; sessions: Session[] }

const newest = (g: Group) => g.sessions[0].updated_at
const hasLive = (g: Group) => g.sessions.some((s) => s.live_in_terminal)

// Folders with a session open in the terminal first, then by their most recent session.
function groupByFolder(sessions: Session[]): Group[] {
  const groups = new Map<string, Group>()
  for (const session of sessions) {
    const key = `${session.account}:${session.cwd}`
    const group = groups.get(key) ?? { key, cwd: session.cwd, account: session.account, sessions: [] }
    group.sessions.push(session)
    groups.set(key, group)
  }
  for (const group of groups.values())
    group.sessions.sort(
      (a, b) => Number(b.live_in_terminal) - Number(a.live_in_terminal) || b.updated_at.localeCompare(a.updated_at),
    )
  return [...groups.values()].sort(
    (a, b) => Number(hasLive(b)) - Number(hasLive(a)) || newest(b).localeCompare(newest(a)),
  )
}

function TerminalRow({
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
  async function resume() {
    try {
      onChange(await api.resume(session.id))
    } catch (error) {
      const live = error instanceof ApiError && error.code === "live_in_terminal"
      toast.error(live ? liveHint : "Não deu para retomar a sessão. Tente de novo.")
    }
  }

  return (
    <li className="grid grid-cols-[minmax(0,1fr)_auto] items-center gap-x-2 rounded-md px-2 py-1 hover:bg-accent/60">
      <button
        type="button"
        onClick={() => onOpen(session.id)}
        aria-label={`Abrir conversa: ${session.title}`}
        className="col-start-1 row-start-1 min-h-11 truncate text-left text-sm sm:min-h-6 xl:col-span-2"
      >
        {session.title}
      </button>
      <div className="col-start-1 row-start-2 flex items-center gap-2 text-xs text-muted-foreground">
        <span className="tabular-nums">{formatAgo(session.updated_at, now)}</span>
        {session.live_in_terminal && (
          <span className="inline-flex items-center gap-1 text-foreground">
            <TerminalIcon aria-hidden className="size-3" />
            Aberta no terminal
          </span>
        )}
      </div>
      {!session.live_in_terminal && (
        <Button
          variant="outline"
          size="xs"
          className="col-start-2 row-span-2 row-start-1 min-h-11 sm:min-h-6 xl:row-span-1 xl:row-start-2"
          onClick={resume}
        >
          Retomar
        </Button>
      )}
    </li>
  )
}

// One line per folder, opened on a tap: a busy folder no longer buries the others.
export function TerminalColumn({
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
  const groups = groupByFolder(sessions)
  const [open, setOpen] = useState(() => new Set<string>())
  if (sessions.length === 0)
    return (
      <p className="rounded-lg border border-dashed p-4 text-sm text-muted-foreground">
        Nenhuma sessão recente no terminal.
      </p>
    )
  const toggle = (key: string) =>
    setOpen((prev) => {
      const next = new Set(prev)
      if (!next.delete(key)) next.add(key)
      return next
    })
  return (
    <div className="space-y-1">
      <p className="pb-2 text-xs text-muted-foreground">{liveHint}</p>
      {groups.map((group) => {
        const expanded = open.has(group.key)
        const count = group.sessions.length
        return (
          <section key={group.key} aria-label={folderName(group.cwd)}>
            <button
              type="button"
              aria-expanded={expanded}
              onClick={() => toggle(group.key)}
              className="grid min-h-11 w-full grid-cols-[auto_minmax(0,1fr)] items-center gap-x-2 rounded-md px-2 py-1 text-left hover:bg-accent/60"
            >
              <ChevronRightIcon
                aria-hidden
                className={cn("size-4 text-muted-foreground transition-transform", expanded && "rotate-90")}
              />
              <span className="flex min-w-0 items-center gap-1.5 text-sm font-medium">
                <span className="truncate font-mono">{folderName(group.cwd)}</span>
                {hasLive(group) && <TerminalIcon aria-label="Aberta no terminal" className="size-3.5 shrink-0" />}
                <span className="ml-auto shrink-0 text-xs font-normal text-muted-foreground tabular-nums">
                  {count}
                  <span className="sr-only">{count === 1 ? " sessão" : " sessões"}</span>
                </span>
              </span>
              <span className="col-start-2 flex min-w-0 items-center gap-x-2 text-xs whitespace-nowrap text-muted-foreground">
                <AccountTag account={group.account} />
                <span className="truncate tabular-nums">{formatAgo(newest(group), now)}</span>
              </span>
            </button>
            {expanded && (
              <ul className="space-y-0.5 pb-2 pl-6">
                {group.sessions.map((session) => (
                  <TerminalRow key={session.id} session={session} now={now} onOpen={onOpen} onChange={onChange} />
                ))}
              </ul>
            )}
          </section>
        )
      })}
    </div>
  )
}
