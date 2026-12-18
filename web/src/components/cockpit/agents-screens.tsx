"use client"

import { BotIcon, ChevronLeftIcon } from "lucide-react"
import Link from "next/link"
import { useParams } from "next/navigation"
import { useEffect, useState } from "react"

import { EmptyState, ErrorState } from "@/components/app/states"
import { Button } from "@/components/ui/button"
import { Skeleton } from "@/components/ui/skeleton"
import { useAgents } from "@/hooks/use-agents"
import { useNow, useSessions } from "@/hooks/use-sessions"
import { type Agent, api } from "@/lib/api"

import { AgentPage, type AgentSection } from "./agent-page"
import { AgentsList, AgentsSettingsRow } from "./agents"
import { AppShell } from "./app-shell"

export function AgentsSettingsLink() {
  return <AgentsSettingsRow agents={useAgents()} />
}

export function AgentsListScreen() {
  const [agents, setAgents] = useState<Agent[] | null>(null)
  const [failed, setFailed] = useState(false)
  const [attempt, setAttempt] = useState(0)
  const now = useNow()

  useEffect(() => {
    let alive = true
    api.agents().then(
      (next) => alive && setAgents(next),
      () => alive && setFailed(true),
    )
    return () => {
      alive = false
    }
  }, [attempt])

  if (failed)
    return (
      <ErrorState
        title="Não deu para carregar os agentes"
        description="O cockpit não respondeu. Tente de novo em instantes."
        onRetry={() => {
          setFailed(false)
          setAttempt((n) => n + 1)
        }}
      />
    )
  if (agents === null) return <Skeleton aria-busy className="h-16 w-full max-w-md rounded-xl" />
  if (agents.length === 0)
    return (
      <EmptyState
        icon={BotIcon}
        title="Nenhum agente nesta máquina"
        description="Um agente aparece aqui quando deixa o arquivo de descrição em ~/.config/agents/."
      />
    )
  return <AgentsList agents={agents} now={now} />
}

export function AgentScreen({ section }: { section: AgentSection }) {
  const { id } = useParams<{ id: string }>()
  const { state, apply } = useSessions()
  return (
    <AppShell sessions={state.status === "ready" ? state.sessions : []} onChange={apply}>
      <div className="mx-auto w-full max-w-6xl flex-1 space-y-4 px-4 py-6 sm:px-8 sm:py-8">
        <Button asChild variant="ghost" className="-ml-3 h-11 md:hidden">
          <Link href="/ajustes">
            <ChevronLeftIcon />
            Ajustes
          </Link>
        </Button>
        <AgentPage id={id} section={section} />
      </div>
    </AppShell>
  )
}
