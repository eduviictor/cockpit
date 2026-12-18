"use client"

import { cn } from "cn"
import { CircleCheckIcon, SearchXIcon } from "lucide-react"
import Link from "next/link"
import { useEffect, useState } from "react"
import { toast } from "sonner"

import { EmptyState, ErrorState } from "@/components/app/states"
import { Button } from "@/components/ui/button"
import { Skeleton } from "@/components/ui/skeleton"
import { Textarea } from "@/components/ui/textarea"
import { useNow } from "@/hooks/use-sessions"
import { type AgentDetail, ApiError, api } from "@/lib/api"
import { formatAgo, formatClock, formatInteger } from "@/lib/format"

import { AgentStatusTag, AlertRow } from "./agents"

const MAX_RULES_BYTES = 20 * 1024
const WARN_RULES_BYTES = 18 * 1024
const RULES_EXAMPLE = "## #pagamentos\nAvise se alguém pedir aprovação ou se houver incidente."

type Load =
  { status: "loading" } | { status: "error" } | { status: "missing" } | { status: "ready"; agent: AgentDetail }

export function AgentPage({ id }: { id: string }) {
  const [load, setLoad] = useState<Load>({ status: "loading" })
  const [attempt, setAttempt] = useState(0)
  const now = useNow()

  useEffect(() => {
    let alive = true
    api.agent(id).then(
      (agent) => alive && setLoad({ status: "ready", agent }),
      (error: unknown) =>
        alive &&
        setLoad({ status: error instanceof ApiError && error.code === "agent_not_found" ? "missing" : "error" }),
    )
    return () => {
      alive = false
    }
  }, [id, attempt])

  if (load.status === "loading") return <AgentSkeleton />
  if (load.status === "missing")
    return (
      <EmptyState
        icon={SearchXIcon}
        title="Esse agente não existe."
        description="Ele pode ter sido removido desta máquina."
        action={
          <Button asChild variant="outline">
            <Link href="/ajustes">Voltar para Ajustes</Link>
          </Button>
        }
      />
    )
  if (load.status === "error")
    return (
      <ErrorState
        title="Não deu para carregar o agente"
        description="O cockpit não respondeu. Tente de novo em instantes."
        onRetry={() => {
          setLoad({ status: "loading" })
          setAttempt((n) => n + 1)
        }}
      />
    )

  const { agent } = load
  return (
    <div className="space-y-8">
      <header className="space-y-1">
        <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
          <h1 className="text-2xl font-semibold max-md:text-[34px] max-md:leading-tight sm:text-3xl">{agent.name}</h1>
          <AgentStatusTag status={agent.status} />
        </div>
        <p className="text-sm text-muted-foreground">{agent.description}</p>
      </header>
      <StatusNotice agent={agent} now={now} />
      <dl className="grid grid-cols-3 gap-px overflow-hidden rounded-xl border bg-border">
        <Metric label="Avisos hoje">
          <span className="font-heading text-4xl tabular-nums sm:text-5xl">{formatInteger(agent.alerts_today)}</span>
        </Metric>
        <Metric label="Mensagens vistas">
          <span className="text-2xl tabular-nums">{formatInteger(agent.seen_today)}</span>
        </Metric>
        <Metric label="Última rodada">
          <span className={cn("text-lg", agent.status === "stopped" && "text-warning-foreground")}>
            {agent.last_run ? formatAgo(agent.last_run, now) : "nunca"}
          </span>
        </Metric>
      </dl>
      <div className="grid gap-8 lg:grid-cols-2">
        <section aria-labelledby="alerts-title" className="min-w-0 space-y-3">
          <h2 id="alerts-title" className="text-lg font-semibold">
            Avisos de hoje
          </h2>
          {agent.alerts.length > 0 ? (
            <ul className="divide-y overflow-hidden rounded-xl border bg-card">
              {agent.alerts.map((alert) => (
                <li key={`${alert.sent_at}-${alert.link}`}>
                  <AlertRow alert={alert} />
                </li>
              ))}
            </ul>
          ) : (
            <div className="rounded-xl border bg-card">
              <EmptyState
                icon={CircleCheckIcon}
                title="Nada precisou de você hoje."
                description={
                  agent.seen_today > 0
                    ? `${agent.name} viu ${formatInteger(agent.seen_today)} ${agent.seen_today === 1 ? "mensagem" : "mensagens"}.`
                    : "Nenhuma mensagem vista hoje ainda."
                }
              />
            </div>
          )}
        </section>
        <RulesEditor agent={agent} />
      </div>
    </div>
  )
}

function Metric({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div className="flex flex-col justify-between gap-2 bg-card p-4">
      <dt className="text-sm text-muted-foreground">{label}</dt>
      <dd>{children}</dd>
    </div>
  )
}

function StatusNotice({ agent, now }: { agent: AgentDetail; now: number }) {
  if (agent.status === "failing" && agent.failing_since)
    return (
      <p role="status" className="rounded-xl bg-destructive/10 px-4 py-3 text-sm">
        {agent.name} está falhando desde {formatClock(agent.failing_since)}. Os avisos podem estar parados; veja o log
        no computador.
      </p>
    )
  if (agent.status === "stopped")
    return (
      <p role="status" className="rounded-xl bg-warning/10 px-4 py-3 text-sm">
        {agent.last_run
          ? `${agent.name} não roda ${formatAgo(agent.last_run, now)} (o normal é a cada ${agent.interval_minutes} min).`
          : `${agent.name} ainda não rodou nenhuma vez.`}
      </p>
    )
  return null
}

function RulesEditor({ agent }: { agent: AgentDetail }) {
  const [saved, setSaved] = useState(agent.rules)
  const [text, setText] = useState(agent.rules)
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const bytes = new TextEncoder().encode(text).length
  const changed = text !== saved

  const save = async () => {
    if (bytes > MAX_RULES_BYTES) {
      setError("O texto passa de 20 KB. Corte um pouco.")
      return
    }
    setSaving(true)
    setError(null)
    try {
      await api.saveRules(agent.id, text)
      setSaved(text)
      toast.success("Regras salvas")
    } catch (caught) {
      setError(
        caught instanceof ApiError && caught.code === "rules_too_large"
          ? "O texto passa de 20 KB. Corte um pouco."
          : "Não salvou. Tente de novo.",
      )
    } finally {
      setSaving(false)
    }
  }

  return (
    <section aria-labelledby="rules-title" className="min-w-0 space-y-3">
      <div className="space-y-1">
        <h2 id="rules-title" className="text-lg font-semibold">
          <label htmlFor="agent-rules">Regras</label>
        </h2>
        <p className="text-sm text-muted-foreground">
          Um título <code className="text-xs">## #canal</code> por canal vigiado. Escreva em português o que precisa de
          você.
        </p>
      </div>
      <Textarea
        id="agent-rules"
        value={text}
        onChange={(event) => setText(event.target.value)}
        placeholder={RULES_EXAMPLE}
        className="max-h-[60vh] min-h-64 resize-y text-base md:min-h-72"
      />
      <div className="flex flex-wrap items-center justify-end gap-3 max-md:flex-col-reverse max-md:items-stretch">
        <p aria-live="polite" className="text-sm max-md:text-center">
          {error ? (
            <span className="text-destructive">{error}</span>
          ) : changed ? (
            <span className="text-warning-foreground">Alterações não salvas</span>
          ) : null}
          {bytes > WARN_RULES_BYTES && (
            <span className="ml-2 text-muted-foreground tabular-nums">{Math.ceil(bytes / 1024)} KB de 20 KB</span>
          )}
        </p>
        <Button onClick={save} disabled={!changed || saving} className="max-md:h-11 max-md:w-full">
          {saving ? "Salvando..." : "Salvar regras"}
        </Button>
      </div>
      <p className="text-sm text-muted-foreground">
        {agent.name} usa as regras novas na próxima rodada (até {agent.interval_minutes} min).
      </p>
    </section>
  )
}

function AgentSkeleton() {
  return (
    <div aria-busy className="space-y-8">
      <Skeleton className="h-9 w-48" />
      <Skeleton className="h-28 w-full rounded-xl" />
      <div className="grid gap-8 lg:grid-cols-2">
        <Skeleton className="h-48 w-full rounded-xl" />
        <Skeleton className="h-72 w-full rounded-xl" />
      </div>
    </div>
  )
}
