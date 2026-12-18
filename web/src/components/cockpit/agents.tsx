"use client"

import { cn } from "cn"
import { ChevronRightIcon, ExternalLinkIcon } from "lucide-react"
import Link from "next/link"
import { usePathname } from "next/navigation"

import type { Agent, AgentAlert, AgentStatus } from "@/lib/api"
import { formatAgo, formatClock, formatDayClock } from "@/lib/format"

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

// The pages of an agent, in the menu under its name on the PC and as tabs on the phone.
export const agentSections = [
  { slug: "", label: "Visão geral", short: "Geral" },
  { slug: "avisos", label: "Avisos", short: "Avisos" },
  { slug: "regras", label: "Regras", short: "Regras" },
  { slug: "configuracoes", label: "Configurações", short: "Config." },
] as const

// Configurações only exists for an agent that declares a settings form.
export const sectionsOf = (agent: Pick<Agent, "has_settings">) =>
  agentSections.filter((section) => section.slug !== "configuracoes" || agent.has_settings)

export const agentHref = (id: string, slug: string) => (slug ? `/agentes/${id}/${slug}` : `/agentes/${id}`)

const navItem = "flex min-h-10 items-center gap-2.5 rounded-md px-2.5 text-sm hover:bg-sidebar-accent"
const navActive = "bg-sidebar-accent font-medium shadow-[inset_3px_0_0_var(--primary)]"

// The menu group of the Oficina pattern: one row per agent, the dot says how it is doing; the open agent
// lists its pages under it.
export function AgentsNav({ agents }: { agents: Agent[] }) {
  const pathname = usePathname()
  if (agents.length === 0) return null
  return (
    <div role="group" aria-labelledby="agents-nav-label" className="pt-3">
      <p id="agents-nav-label" className="px-2.5 pb-1 text-xs font-medium text-muted-foreground">
        Agentes
      </p>
      {agents.map((agent) => {
        const open = pathname === `/agentes/${agent.id}` || pathname.startsWith(`/agentes/${agent.id}/`)
        return (
          <div key={agent.id}>
            <Link href={agentHref(agent.id, "")} className={navItem}>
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
            {open && (
              // a guide line under the agent so its pages read as its children, not as siblings
              <div className="ml-[17px] space-y-0.5 border-l pl-2">
                {sectionsOf(agent).map((section) => {
                  const href = agentHref(agent.id, section.slug)
                  const active = pathname === href
                  return (
                    <Link
                      key={section.slug}
                      href={href}
                      aria-current={active ? "page" : undefined}
                      className={cn(navItem, "text-muted-foreground", active && cn(navActive, "text-foreground"))}
                    >
                      {section.label}
                    </Link>
                  )
                })}
              </div>
            )}
          </div>
        )
      })}
    </div>
  )
}

// The way in on the phone, where the tab bar has no room left.
export function AgentsSettingsRow({ agents }: { agents: Agent[] }) {
  if (agents.length === 0) return null
  const worst = worstFirst.find((status) => agents.some((a) => a.status === status)) ?? "ok"
  return (
    <Link href="/agentes" className="flex min-h-14 items-center gap-3 px-4 py-2 hover:bg-muted/50">
      <AgentDot status={worst} />
      <span className="flex-1 text-base">
        Agentes<span className="sr-only">, {agentStatusLabel[worst]}</span>
      </span>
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

// The two categories the docs name get a word; any other shows as the agent wrote it.
const categoryLabel = (category: string) =>
  category === "incident" ? "Incidente" : category === "needs_you" ? "Pedido" : category

export function AlertRow({ alert, withDate = false }: { alert: AgentAlert; withDate?: boolean }) {
  const incident = alert.category === "incident"
  // The link comes from the agent's file: only https leaves the app, anything else is plain text.
  const safe = alert.link.startsWith("https://")
  const body = (
    <>
      <span className="min-w-0 flex-1">
        <span className="flex items-start gap-3">
          <span className="line-clamp-2 font-medium md:truncate">{alert.summary}</span>
          <span className="ml-auto shrink-0 text-sm text-muted-foreground tabular-nums">
            {withDate ? formatDayClock(alert.sent_at) : formatClock(alert.sent_at)}
          </span>
        </span>
        <span className="flex items-center gap-2 text-sm text-muted-foreground">
          <span className="inline-flex w-20 shrink-0 items-center gap-1.5">
            <span
              aria-hidden
              className={cn("size-2 shrink-0 rounded-full", incident ? "bg-destructive" : "bg-warning")}
            />
            <span className="min-w-0 truncate">{categoryLabel(alert.category)}</span>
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
