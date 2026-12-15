"use client"

import { cn } from "cn"
import { GaugeIcon } from "lucide-react"
import { useEffect, useState } from "react"

import { EmptyState, ErrorState } from "@/components/app/states"
import { Skeleton } from "@/components/ui/skeleton"
import { useNow } from "@/hooks/use-sessions"
import { type Account, api, type PlanUsage } from "@/lib/api"
import { formatReset } from "@/lib/format"

import { AccountTag } from "./status"

// The server asks claude.ai at most this often, so polling faster only repeats the same answer.
const EVERY_MS = 5 * 60_000
const windowLabel = { five_hour: "5 horas", seven_day: "Semana" } as const
const accounts: Account[] = ["personal", "work"]

// On the board it is a quiet strip that hides on failure; as the Uso page it shows every state.
export function PlanUsageStrip({ page = false }: { page?: boolean }) {
  const [usage, setUsage] = useState<PlanUsage[]>([])
  const [status, setStatus] = useState<"loading" | "error" | "ready">("loading")
  const [attempt, setAttempt] = useState(0)
  const now = useNow()

  useEffect(() => {
    let alive = true
    const load = () =>
      api.usage().then(
        (next) => {
          if (!alive) return
          setUsage(next)
          setStatus("ready")
        },
        // The board must not fail because claude.ai did not answer: the strip only hides.
        () => alive && setStatus((current) => (current === "ready" ? current : "error")),
      )
    load()
    const timer = setInterval(load, EVERY_MS)
    return () => {
      alive = false
      clearInterval(timer)
    }
  }, [attempt])

  if (page && status === "loading") return <Skeleton aria-busy className="h-40 w-full" />
  if (page && status === "error")
    return (
      <ErrorState
        title="Não deu para ler o uso do plano"
        description="O claude.ai não respondeu. Tente de novo em instantes."
        onRetry={() => {
          setStatus("loading")
          setAttempt((n) => n + 1)
        }}
      />
    )
  const shown = accounts.filter((account) => usage.some((u) => u.account === account))
  if (shown.length === 0)
    return page ? (
      <EmptyState
        icon={GaugeIcon}
        title="Sem dados de uso"
        description="Nenhuma conta mostrou limite do plano ainda."
      />
    ) : null
  return (
    <section
      aria-label="Uso do plano"
      className={cn("grid gap-px overflow-hidden rounded-lg border bg-border", shown.length > 1 && "sm:grid-cols-2")}
    >
      {shown.map((account) => (
        <div key={account} className="space-y-3 bg-card p-4">
          <AccountTag account={account} />
          {usage
            .filter((u) => u.account === account)
            .map((u) => (
              <Meter key={u.window} usage={u} now={now} />
            ))}
        </div>
      ))}
    </section>
  )
}

function Meter({ usage, now }: { usage: PlanUsage; now: number }) {
  const value = Math.min(100, Math.max(0, Math.round(usage.used_pct)))
  const full = value >= 95
  const high = value >= 80
  return (
    <div className="space-y-1.5">
      <div className="flex items-baseline gap-2 text-sm">
        <span>{windowLabel[usage.window]}</span>
        <span
          className={cn(
            "ml-auto font-medium tabular-nums",
            full ? "text-destructive" : high && "text-warning-foreground",
          )}
        >
          {value}%
        </span>
      </div>
      <div
        role="meter"
        aria-label={`${windowLabel[usage.window]}: ${value}% usado`}
        aria-valuenow={value}
        aria-valuemin={0}
        aria-valuemax={100}
        className="h-1.5 overflow-hidden rounded-full bg-muted"
      >
        <div
          className={cn(
            "h-full rounded-full",
            full ? "bg-destructive" : high ? "bg-warning" : "bg-muted-foreground/50",
          )}
          style={{ width: `${value}%` }}
        />
      </div>
      {usage.resets_at && <p className="text-xs text-muted-foreground">Renova {formatReset(usage.resets_at, now)}</p>}
    </div>
  )
}
