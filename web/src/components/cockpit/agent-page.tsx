"use client"

import { cn } from "cn"
import { BellOffIcon, CircleCheckIcon, SearchXIcon } from "lucide-react"
import Link from "next/link"
import { useSearchParams } from "next/navigation"
import { useEffect, useState } from "react"
import { toast } from "sonner"

import { EmptyState, ErrorState } from "@/components/app/states"
import { Button } from "@/components/ui/button"
import { Skeleton } from "@/components/ui/skeleton"
import { Textarea } from "@/components/ui/textarea"
import { useNow } from "@/hooks/use-sessions"
import { type AgentAlert, type AgentDetail, ApiError, api } from "@/lib/api"
import { formatAgo, formatClock, formatDayClock, formatInteger } from "@/lib/format"

import { AgentSettingsForm } from "./agent-settings"
import { agentHref, AgentStatusTag, AlertRow, sectionsOf } from "./agents"

const MAX_RULES_BYTES = 20 * 1024
const WARN_RULES_BYTES = 18 * 1024

export type AgentSection = "" | "avisos" | "regras" | "configuracoes"

type Load =
  { status: "loading" } | { status: "error" } | { status: "missing" } | { status: "ready"; agent: AgentDetail }

export function AgentPage({ id, section }: { id: string; section: AgentSection }) {
  const params = useSearchParams()
  const week = section === "avisos" && params.get("dias") === "7"
  const [load, setLoad] = useState<Load>({ status: "loading" })
  const [attempt, setAttempt] = useState(0)
  const now = useNow()

  useEffect(() => {
    let alive = true
    api.agent(id, week ? 7 : 1).then(
      (agent) => alive && setLoad({ status: "ready", agent }),
      (error: unknown) =>
        alive &&
        setLoad({ status: error instanceof ApiError && error.code === "agent_not_found" ? "missing" : "error" }),
    )
    return () => {
      alive = false
    }
  }, [id, week, attempt])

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
    <div className="space-y-6">
      <header className="space-y-1">
        <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
          <h1 className="text-2xl font-semibold max-md:text-[34px] max-md:leading-tight sm:text-3xl">{agent.name}</h1>
          <AgentStatusTag status={agent.status} />
        </div>
        <p className="text-sm text-muted-foreground">{agent.description}</p>
      </header>
      <SectionTabs agent={agent} section={section} />
      <StatusNotice agent={agent} now={now} />
      {section === "" && <Overview agent={agent} now={now} />}
      {section === "avisos" && <Alerts agent={agent} week={week} />}
      {section === "configuracoes" &&
        (agent.has_settings ? (
          <AgentSettingsForm agent={agent} />
        ) : (
          <EmptyState
            icon={BellOffIcon}
            title="Este agente não tem configurações"
            description="Ele não declarou um formulário de configurações no descritor."
          />
        ))}
      {section === "regras" &&
        (agent.rules === null ? (
          <EmptyState
            icon={BellOffIcon}
            title="Este agente não tem regras"
            description="Ele não declarou um arquivo de regras no descritor."
          />
        ) : agent.rules_unreadable ? (
          <ErrorState
            title="Não deu para ler o arquivo de regras"
            description="Ele existe, mas o cockpit não conseguiu abrir. Veja o log no computador."
            onRetry={() => {
              setLoad({ status: "loading" })
              setAttempt((n) => n + 1)
            }}
          />
        ) : (
          <RulesEditor agent={agent} rules={agent.rules} />
        ))}
    </div>
  )
}

// On the phone the menu is gone, so the agent's pages become tabs at the top.
function SectionTabs({ agent, section }: { agent: AgentDetail; section: AgentSection }) {
  return (
    <nav aria-label="Páginas do agente" className="flex rounded-lg bg-muted p-1 md:hidden">
      {sectionsOf(agent).map((item) => {
        const active = item.slug === section
        return (
          <Link
            key={item.slug}
            href={agentHref(agent.id, item.slug)}
            aria-current={active ? "page" : undefined}
            className={cn(
              "flex min-h-11 flex-1 items-center justify-center rounded-md text-sm text-muted-foreground",
              active && "bg-background font-medium text-foreground shadow-xs",
            )}
          >
            {item.short}
          </Link>
        )
      })}
    </nav>
  )
}

function Overview({ agent, now }: { agent: AgentDetail; now: number }) {
  return (
    <>
      <dl className="grid grid-cols-3 gap-px overflow-hidden rounded-xl border bg-border">
        <Metric label="Avisos hoje">
          <span className="font-heading text-4xl tabular-nums sm:text-5xl">{formatInteger(agent.alerts_today)}</span>
        </Metric>
        <Metric label="Vistos hoje">
          <span className="text-2xl tabular-nums">{formatInteger(agent.seen_today)}</span>
        </Metric>
        <Metric label="Última rodada">
          <span className={cn("text-lg", agent.status === "stopped" && "text-warning-foreground")}>
            {agent.last_run ? formatAgo(agent.last_run, now) : "nunca"}
          </span>
        </Metric>
      </dl>
      <section aria-labelledby="today-title" className="space-y-3">
        <h2 id="today-title" className="text-lg font-semibold">
          Avisos de hoje
        </h2>
        <AlertList agent={agent} alerts={agent.alerts} withDate={false} />
      </section>
    </>
  )
}

function Alerts({ agent, week }: { agent: AgentDetail; week: boolean }) {
  const base = agentHref(agent.id, "avisos")
  const chip = (label: string, on: boolean, href: string) => (
    <Link
      href={href}
      aria-current={on ? "page" : undefined}
      className={cn(
        "inline-flex min-h-11 items-center rounded-full border px-4 text-sm text-muted-foreground md:min-h-9",
        on && "border-primary bg-primary/10 font-medium text-foreground",
      )}
    >
      {label}
    </Link>
  )
  return (
    <section aria-label="Avisos" className="space-y-3">
      <div className="flex gap-2">
        {chip("Hoje", !week, base)}
        {chip("7 dias", week, `${base}?dias=7`)}
      </div>
      <AlertList agent={agent} alerts={agent.alerts} withDate={week} />
    </section>
  )
}

function AlertList({ agent, alerts, withDate }: { agent: AgentDetail; alerts: AgentAlert[]; withDate: boolean }) {
  if (alerts.length > 0)
    return (
      <ul className="divide-y overflow-hidden rounded-xl border bg-card">
        {alerts.map((alert) => (
          <li key={`${alert.sent_at}-${alert.link}`}>
            <AlertRow alert={alert} withDate={withDate} />
          </li>
        ))}
      </ul>
    )
  return (
    <div className="rounded-xl border bg-card">
      <EmptyState
        icon={CircleCheckIcon}
        title={withDate ? "Nada precisou de você nos últimos 7 dias." : "Nada precisou de você hoje."}
        description={
          agent.seen_today > 0
            ? `${agent.name} viu ${formatInteger(agent.seen_today)} ${agent.seen_today === 1 ? "item" : "itens"} hoje.`
            : `${agent.name} ainda não viu nada hoje.`
        }
      />
    </div>
  )
}

// "09:30" when it was today, "05/12 09:30" when it started on another day.
const since = (iso: string) =>
  new Date(iso).toDateString() === new Date().toDateString() ? formatClock(iso) : formatDayClock(iso)

function Metric({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div className="flex flex-col justify-between gap-2 bg-card p-4">
      <dt className="text-sm text-muted-foreground">{label}</dt>
      <dd>{children}</dd>
    </div>
  )
}

function StatusNotice({ agent, now }: { agent: AgentDetail; now: number }) {
  if (agent.status === "failing")
    return (
      <p role="status" className="rounded-xl bg-destructive/10 px-4 py-3 text-sm">
        {agent.failing_since
          ? `${agent.name} está falhando desde ${since(agent.failing_since)}.`
          : `${agent.name} está falhando.`}{" "}
        Os avisos podem estar parados; veja o log no computador.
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

function RulesEditor({ agent, rules }: { agent: AgentDetail; rules: string }) {
  const [saved, setSaved] = useState(rules)
  const [text, setText] = useState(rules)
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
    <section aria-labelledby="rules-title" className="max-w-3xl space-y-3">
      <div className="space-y-1">
        <h2 id="rules-title" className="text-lg font-semibold">
          <label htmlFor="agent-rules">Regras</label>
        </h2>
        <p className="text-sm text-muted-foreground">
          {agent.rules_hint || `O texto que ${agent.name} relê a cada rodada.`}
        </p>
      </div>
      <Textarea
        id="agent-rules"
        value={text}
        onChange={(event) => setText(event.target.value)}
        placeholder={`Escreva aqui o que ${agent.name} deve vigiar e quando avisar você.`}
        className="max-h-[60vh] min-h-64 resize-y text-base md:min-h-80"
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
    <div aria-busy className="space-y-6">
      <Skeleton className="h-9 w-48" />
      <Skeleton className="h-28 w-full rounded-xl" />
      <Skeleton className="h-48 w-full rounded-xl" />
    </div>
  )
}
