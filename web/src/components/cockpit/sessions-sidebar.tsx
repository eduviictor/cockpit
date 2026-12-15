"use client"

import { cn } from "cn"
import { ChevronRightIcon, LayoutDashboardIcon, PlusIcon, TerminalIcon, XIcon } from "lucide-react"
import Link from "next/link"
import { useState } from "react"

import { BrandMark } from "@/components/brand-mark"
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
import { accountLabel, folderName, matchesSearch, PLAN_TOOL, type Session } from "@/lib/api"

import { shownHandoff, verdict, verdictText } from "./handoff"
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

type ItemProps = { now: number; activeId?: string; onOpen: (id: string) => void }

function SessionItem({ session, now, activeId, onOpen }: ItemProps & { session: Session }) {
  const waiting = needsYou(session)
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
        {waiting && session.waiting_since && <Waited since={session.waiting_since} now={now} />}
      </SidebarMenuButton>
    </SidebarMenuItem>
  )
}

function FoldedGroup({
  label,
  sessions,
  now,
  activeId,
  onOpen,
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
            <SessionItem key={session.id} session={session} now={now} activeId={activeId} onOpen={onOpen} />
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
  onNew,
}: ItemProps & {
  sessions: Session[]
  onNew: () => void
}) {
  const [query, setQuery] = useState("")
  const found = query.trim() ? sessions.filter((s) => matchesSearch(s, query)) : null
  const shown = sessions.filter((s) => !s.archived)
  const ours = shown.filter((s) => s.origin !== "terminal")
  const live = [...ours.filter((s) => s.status !== "paused"), ...shown.filter((s) => s.live_in_terminal)]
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
              <SidebarMenuButton asChild isActive={!activeId} className="min-h-11">
                <Link href="/" aria-current={activeId ? undefined : "page"}>
                  <LayoutDashboardIcon />
                  Painel
                </Link>
              </SidebarMenuButton>
            </SidebarMenuItem>
          </SidebarMenu>
        </SidebarGroup>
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
                <SessionItem key={session.id} session={session} now={now} activeId={activeId} onOpen={onOpen} />
              ))}
            </SidebarMenu>
          </SidebarGroup>
        ) : (
          <>
            {groupByFolder(live).map(([cwd, items]) => (
              <SidebarGroup key={cwd} className="py-1">
                <SidebarGroupLabel className="gap-2">
                  <span className="truncate font-mono">{folderName(cwd)}</span>
                  <span className="ml-auto shrink-0">{accountLabel[items[0].account]}</span>
                </SidebarGroupLabel>
                <SidebarMenu>
                  {items.map((session) => (
                    <SessionItem key={session.id} session={session} now={now} activeId={activeId} onOpen={onOpen} />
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
            />
            <FoldedGroup
              label={`Arquivadas (${archived.length})`}
              sessions={archived}
              now={now}
              activeId={activeId}
              onOpen={onOpen}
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
