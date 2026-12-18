"use client"

import { cn } from "cn"
import { ChevronRightIcon, ExternalLinkIcon } from "lucide-react"
import Link from "next/link"
import { usePathname } from "next/navigation"

import {
  SidebarGroup,
  SidebarGroupLabel,
  SidebarMenu,
  SidebarMenuButton,
  SidebarMenuItem,
} from "@/components/ui/sidebar"
import type { Agent, AgentAlert, AgentStatus } from "@/lib/api"
import { formatAgo, formatClock } from "@/lib/format"

export const agentStatusLabel: Record<AgentStatus, string> = { ok: "Ok", failing: "Falhando", stopped: "Parado" }

const worstFirst: AgentStatus[] = ["failing", "stopped", "ok"]

export function AgentDot({ status, className }: { status: AgentStatus; className?: string }) {
  return (
    <span
      aria-hidden
      className={cn(
        "size-2 shrink-0 rounded-full",
        status === "ok" && "bg-success",
        status === "stopped" && "bg-muted-foreground",
        status === "failing" && "bg-destructive ring-[3px] ring-destructive/25",
        className,
      )}
    />
  )
}

export function AgentStatusTag({ status }: { status: AgentStatus }) {
  return (
    <span className="inline-flex items-center gap-1.5 text-sm font-medium">
      <AgentDot status={status} />
      {agentStatusLabel[status]}
    </span>
  )
}

// The menu group of the Oficina pattern: one row per agent, the dot says how it is doing.
export function AgentsNav({ agents }: { agents: Agent[] }) {
  const pathname = usePathname()
  if (agents.length === 0) return null
  return (
    <SidebarGroup className="py-1">
      <SidebarGroupLabel>Agentes</SidebarGroupLabel>
      <SidebarMenu>
        {agents.map((agent) => {
          const href = `/agentes/${agent.id}`
          const active = pathname === href
          return (
            <SidebarMenuItem key={agent.id}>
              <SidebarMenuButton
                asChild
                isActive={active}
                className={cn("min-h-11", active && "shadow-[inset_3px_0_0_var(--primary)]")}
              >
                <Link href={href} aria-current={active ? "page" : undefined}>
                  <span className="flex size-4 shrink-0 items-center justify-center">
                    <AgentDot status={agent.status} />
                  </span>
                  <span className="truncate">{agent.name}</span>
                  <span className="sr-only">, {agentStatusLabel[agent.status]}</span>
                  {agent.alerts_today > 0 && (
                    <span className="ml-auto text-xs text-muted-foreground tabular-nums">
                      {agent.alerts_today}
                      <span className="sr-only"> avisos hoje</span>
                    </span>
                  )}
                </Link>
              </SidebarMenuButton>
            </SidebarMenuItem>
          )
        })}
      </SidebarMenu>
    </SidebarGroup>
  )
}

// The way in on the phone, where the tab bar has no room left.
export function AgentsSettingsRow({ agents }: { agents: Agent[] }) {
  if (agents.length === 0) return null
  const worst = worstFirst.find((status) => agents.some((a) => a.status === status)) ?? "ok"
  return (
    <Link href="/agentes" className="flex min-h-14 items-center gap-3 px-4 py-2 hover:bg-muted/50">
      <AgentDot status={worst} />
      <span className="flex-1 text-base">Agentes</span>
      <span className="text-sm text-muted-foreground">
        {agents.length === 1 ? "1 agente" : `${agents.length} agentes`}
      </span>
      <ChevronRightIcon aria-hidden className="size-4 text-muted-foreground" />
    </Link>
  )
}

export function AgentsList({ agents, now }: { agents: Agent[]; now: number }) {
  return (
    <ul className="max-w-md divide-y overflow-hidden rounded-xl border bg-card">
      {agents.map((agent) => (
        <li key={agent.id}>
          <Link href={`/agentes/${agent.id}`} className="flex min-h-16 items-center gap-3 px-4 py-2 hover:bg-muted/50">
            <AgentDot status={agent.status} />
            <span className="min-w-0 flex-1">
              <span className="block truncate font-medium">{agent.name}</span>
              <span className="block truncate text-sm text-muted-foreground">{agent.description}</span>
            </span>
            <span className="shrink-0 text-right text-sm text-muted-foreground">
              <span className="block">{agentStatusLabel[agent.status]}</span>
              <span className="block tabular-nums">
                {agent.status === "ok" ? alertsText(agent.alerts_today) : lastRunText(agent, now)}
              </span>
            </span>
            <ChevronRightIcon aria-hidden className="size-4 shrink-0 text-muted-foreground" />
          </Link>
        </li>
      ))}
    </ul>
  )
}

export const alertsText = (n: number) => (n === 1 ? "1 aviso hoje" : `${n} avisos hoje`)

export const lastRunText = (agent: Agent, now: number) =>
  agent.last_run ? formatAgo(agent.last_run, now) : "nunca rodou"

const categoryLabel = (category: string) => (category === "incident" ? "Incidente" : "Pedido")

export function AlertRow({ alert }: { alert: AgentAlert }) {
  const incident = alert.category === "incident"
  // The link comes from the agent's file: only https leaves the app, anything else is plain text.
  const safe = alert.link.startsWith("https://")
  const body = (
    <>
      <span className="min-w-0 flex-1">
        <span className="flex items-start gap-3">
          <span className="line-clamp-2 font-medium md:truncate">{alert.summary}</span>
          <span className="ml-auto shrink-0 text-sm text-muted-foreground tabular-nums">
            {formatClock(alert.sent_at)}
          </span>
        </span>
        <span className="flex items-center gap-2 text-sm text-muted-foreground">
          <span className="inline-flex w-20 shrink-0 items-center gap-1.5">
            <span aria-hidden className={cn("size-2 rounded-full", incident ? "bg-destructive" : "bg-warning")} />
            {categoryLabel(alert.category)}
          </span>
          <span className="truncate">
            {alert.author} em {alert.place}
          </span>
        </span>
      </span>
      {safe && <ExternalLinkIcon aria-hidden className="size-4 shrink-0 text-muted-foreground" />}
    </>
  )
  const row = "flex min-h-16 items-center gap-3 px-4 py-2"
  return safe ? (
    <a href={alert.link} target="_blank" rel="noopener noreferrer" className={cn(row, "hover:bg-muted/50")}>
      {body}
    </a>
  ) : (
    <div className={row}>{body}</div>
  )
}
