"use client"

import { cn } from "cn"
import {
  ArchiveIcon,
  ArchiveRestoreIcon,
  ChevronRightIcon,
  LayoutDashboardIcon,
  PinIcon,
  PlusIcon,
  TerminalIcon,
  XIcon,
} from "lucide-react"
import Link from "next/link"
import { usePathname } from "next/navigation"
import { useState } from "react"

import { BrandMark } from "@/components/brand-mark"
import { AgentsNav } from "@/components/cockpit/agents"
import { NotificationsToggle } from "@/components/cockpit/notifications-toggle"
import { VersionStatus } from "@/components/cockpit/version-status"
import { ThemeToggle } from "@/components/theme-toggle"
import { Button } from "@/components/ui/button"
import {
  Sidebar,
  SidebarContent,
  SidebarFooter,
  SidebarGroup,
  SidebarGroupLabel,
  SidebarHeader,
  SidebarInput,
  SidebarMenu,
  SidebarMenuButton,
  SidebarMenuItem,
} from "@/components/ui/sidebar"
import { useAgents } from "@/hooks/use-agents"
import { accountLabel, folderName, matchesSearch, PLAN_TOOL, type Session } from "@/lib/api"

import { shownHandoff, verdict, verdictText } from "./handoff"
import { archiveSession, pinSession } from "./session-actions"
import { backgroundText, markStatus, needsYou, stalledFor, stalledText, StatusMark, Waited } from "./status"

export function groupByFolder(sessions: Session[]) {
  const groups = new Map<string, Session[]>()
  for (const session of sessions) groups.set(session.cwd, [...(groups.get(session.cwd) ?? []), session])
  return [...groups.entries()]
}

export function activityText(session: Session, handoff: ReturnType<typeof shownHandoff>, stalled: number | null) {
  if (handoff) return verdict(handoff)
  if (session.pending) {
    if (session.pending.tool === PLAN_TOOL) return "Plano pronto para aprovar"
    return session.pending.questions.length ? `Pergunta: ${session.pending.summary}` : session.pending.summary
  }
  if (session.live_in_terminal) return "Aberta no terminal"
  if (stalled !== null) return stalledText(stalled)
  return backgroundText(session) ?? session.last_activity
}

type ItemProps = {
  now: number
  activeId?: string
  onOpen: (id: string) => void
  onChange: (session: Session) => void
}

const shown = "group-hover/menu-item:opacity-100 group-focus-within/menu-item:opacity-100"
const action =
  "size-7 rounded-md text-muted-foreground hover:bg-sidebar-accent hover:text-sidebar-accent-foreground focus-visible:ring-2 focus-visible:ring-sidebar-ring focus-visible:outline-none [&_svg]:size-3.5"

// The pin stays in sight, faint, so a session is one click from the top; archive waits for the mouse.
function RowActions({ session, onChange }: { session: Session; onChange: (session: Session) => void }) {
  // Open in the terminal it is the terminal's: nothing here would take.
  if (session.live_in_terminal) return null
  const waitingTime = needsYou(session) && !session.pinned
  return (
    <div className="absolute top-1/2 right-1 flex -translate-y-1/2 items-center">
      <button
        type="button"
        className={cn(action, "grid place-items-center opacity-0", shown)}
        aria-label={session.archived ? "Desarquivar" : "Arquivar"}
        title={session.archived ? "Desarquivar" : "Arquivar"}
        onClick={() => void archiveSession(session.id, !session.archived, onChange)}
      >
        {session.archived ? <ArchiveRestoreIcon aria-hidden /> : <ArchiveIcon aria-hidden />}
      </button>
      {!session.archived && (
        <button
          type="button"
          aria-pressed={session.pinned}
          className={cn(
            action,
            "grid place-items-center",
            session.pinned ? "text-primary hover:text-primary" : "text-muted-foreground/50",
            waitingTime && cn("opacity-0", shown),
          )}
          aria-label={session.pinned ? "Desafixar" : "Fixar no topo"}
          title={session.pinned ? "Desafixar" : "Fixar no topo"}
          onClick={() => void pinSession(session.id, !session.pinned, onChange)}
        >
          <PinIcon aria-hidden className={cn(session.pinned && "fill-current")} />
        </button>
      )}
    </div>
  )
}

function SessionItem({ session, now, activeId, onOpen, onChange }: ItemProps & { session: Session }) {
  const waiting = needsYou(session)
  const actions = !session.live_in_terminal
  // Room for what shows at rest (the pin), and for both buttons under the mouse.
  const pinAtRest = actions && !session.archived && (session.pinned || !waiting)
  const active = session.id === activeId
  const handoff = shownHandoff(session)
  const stalled = stalledFor(session, now)
  return (
    <SidebarMenuItem>
      <SidebarMenuButton
        aria-current={active ? "page" : undefined}
        onClick={() => onOpen(session.id)}
        // The open one gets a bar, so a waiting session keeps its amber background.
        className={cn(
          "h-auto min-h-11 py-1.5",
          waiting && "bg-warning/10",
          active && "shadow-[inset_3px_0_0_var(--primary)]",
          active && !waiting && "bg-sidebar-accent",
          pinAtRest && "pr-9",
          actions && (session.archived ? "group-hover/menu-item:pr-9" : "group-hover/menu-item:pr-16"),
          actions && (session.archived ? "group-focus-within/menu-item:pr-9" : "group-focus-within/menu-item:pr-16"),
        )}
      >
        {/* One icon column for dots and icons alike, so sibling rows line up. */}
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
          <span
            className={cn(
              "truncate text-xs text-muted-foreground",
              session.status === "crashed" && "text-destructive",
              handoff && verdictText(handoff),
              stalled !== null && "font-medium text-warning-foreground",
            )}
          >
            {activityText(session, handoff, stalled)}
          </span>
        </span>
        {waiting && session.waiting_since && (
          <Waited
            since={session.waiting_since}
            now={now}
            className={cn(actions && "group-focus-within/menu-item:hidden group-hover/menu-item:hidden")}
          />
        )}
      </SidebarMenuButton>
      <RowActions session={session} onChange={onChange} />
    </SidebarMenuItem>
  )
}

function FoldedGroup({
  label,
  sessions,
  now,
  activeId,
  onOpen,
  onChange,
}: ItemProps & {
  label: string
  sessions: Session[]
}) {
  // The open conversation stays visible in the menu even when it sits in the folded group.
  const [open, setOpen] = useState(() => sessions.some((s) => s.id === activeId))
  if (sessions.length === 0) return null
  return (
    <SidebarGroup className="py-1">
      <SidebarMenu>
        <SidebarMenuItem>
          <SidebarMenuButton onClick={() => setOpen((v) => !v)} aria-expanded={open} className="text-muted-foreground">
            <ChevronRightIcon className={cn("transition-transform", open && "rotate-90")} />
            {label}
          </SidebarMenuButton>
        </SidebarMenuItem>
        {open &&
          sessions.map((session) => (
            <SessionItem
              key={session.id}
              session={session}
              now={now}
              activeId={activeId}
              onOpen={onOpen}
              onChange={onChange}
            />
          ))}
      </SidebarMenu>
    </SidebarGroup>
  )
}

export function SessionsSidebar({
  sessions,
  now,
  activeId,
  onOpen,
  onChange,
  onNew,
}: ItemProps & {
  sessions: Session[]
  onNew: () => void
}) {
  const [query, setQuery] = useState("")
  const agents = useAgents()
  const pathname = usePathname()
  const onBoard = !activeId && pathname === "/"
  const found = query.trim() ? sessions.filter((s) => matchesSearch(s, query)) : null
  const visible = sessions.filter((s) => !s.archived)
  const pinned = visible.filter((s) => s.pinned)
  const rest = visible.filter((s) => !s.pinned)
  const ours = rest.filter((s) => s.origin !== "terminal")
  const live = [...ours.filter((s) => s.status !== "paused"), ...rest.filter((s) => s.live_in_terminal)]
  const paused = ours.filter((s) => s.status === "paused")
  const archived = sessions.filter((s) => s.archived)

  return (
    <Sidebar>
      <SidebarHeader className="flex-row items-center justify-between px-3 pt-4">
        <BrandMark />
        <Button size="icon-sm" aria-label="Nova sessão" onClick={onNew}>
          <PlusIcon />
        </Button>
      </SidebarHeader>
      <SidebarContent>
        <SidebarGroup className="py-1">
          <SidebarMenu>
            <SidebarMenuItem>
              <SidebarMenuButton asChild isActive={onBoard} className="min-h-11">
                <Link href="/" aria-current={onBoard ? "page" : undefined}>
                  <LayoutDashboardIcon />
                  Painel
                </Link>
              </SidebarMenuButton>
            </SidebarMenuItem>
          </SidebarMenu>
        </SidebarGroup>
        <AgentsNav agents={agents} />
        <SidebarGroup className="relative py-1">
          <label htmlFor="sidebar-search" className="sr-only">
            Buscar sessão
          </label>
          <SidebarInput
            id="sidebar-search"
            type="search"
            placeholder="Buscar sessão"
            value={query}
            onChange={(event) => setQuery(event.target.value)}
            className="h-11 pr-11 md:h-9 md:pr-9 [&::-webkit-search-cancel-button]:hidden"
          />
          {query && (
            <Button
              variant="ghost"
              size="icon"
              className="absolute top-1 right-2 size-11 md:size-9"
              aria-label="Limpar busca"
              onClick={() => setQuery("")}
            >
              <XIcon />
            </Button>
          )}
        </SidebarGroup>
        {found ? (
          <SidebarGroup className="py-1">
            <SidebarGroupLabel>
              {found.length === 0 ? "Nada encontrado" : found.length === 1 ? "1 sessão" : `${found.length} sessões`}
            </SidebarGroupLabel>
            <SidebarMenu aria-label="Resultados da busca">
              {found.map((session) => (
                <SessionItem
                  key={session.id}
                  session={session}
                  now={now}
                  activeId={activeId}
                  onOpen={onOpen}
                  onChange={onChange}
                />
              ))}
            </SidebarMenu>
          </SidebarGroup>
        ) : (
          <>
            {pinned.length > 0 && (
              <SidebarGroup className="py-1">
                <SidebarGroupLabel>Fixadas</SidebarGroupLabel>
                <SidebarMenu aria-label="Fixadas">
                  {pinned.map((session) => (
                    <SessionItem
                      key={session.id}
                      session={session}
                      now={now}
                      activeId={activeId}
                      onOpen={onOpen}
                      onChange={onChange}
                    />
                  ))}
                </SidebarMenu>
              </SidebarGroup>
            )}
            {groupByFolder(live).map(([cwd, items]) => (
              <SidebarGroup key={cwd} className="py-1">
                <SidebarGroupLabel className="gap-2">
                  <span className="truncate font-mono">{folderName(cwd)}</span>
                  <span className="ml-auto shrink-0">{accountLabel[items[0].account]}</span>
                </SidebarGroupLabel>
                <SidebarMenu>
                  {items.map((session) => (
                    <SessionItem
                      key={session.id}
                      session={session}
                      now={now}
                      activeId={activeId}
                      onOpen={onOpen}
                      onChange={onChange}
                    />
                  ))}
                </SidebarMenu>
              </SidebarGroup>
            ))}
            <FoldedGroup
              label={paused.length === 1 ? "1 pausada" : `${paused.length} pausadas`}
              sessions={paused}
              now={now}
              activeId={activeId}
              onOpen={onOpen}
              onChange={onChange}
            />
            <FoldedGroup
              label={`Arquivadas (${archived.length})`}
              sessions={archived}
              now={now}
              activeId={activeId}
              onOpen={onOpen}
              onChange={onChange}
            />
          </>
        )}
      </SidebarContent>
      <SidebarFooter className="gap-1">
        <NotificationsToggle />
        <div className="flex items-start gap-2 pl-2">
          <VersionStatus />
          <div className="ml-auto">
            <ThemeToggle />
          </div>
        </div>
      </SidebarFooter>
    </Sidebar>
  )
}
