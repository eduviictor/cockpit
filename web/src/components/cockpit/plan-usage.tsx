"use client"

import { cn } from "cn"
import { GaugeIcon } from "lucide-react"
import Link from "next/link"
import { useEffect, useState } from "react"

import { EmptyState, ErrorState } from "@/components/app/states"
import { Skeleton } from "@/components/ui/skeleton"
import { useIsMobile } from "@/hooks/use-mobile"
import { useNow } from "@/hooks/use-sessions"
import { type Account, api, type PlanUsage } from "@/lib/api"
import { formatReset } from "@/lib/format"

import { AccountTag } from "./status"

// The server asks claude.ai at most this often, so polling faster only repeats the same answer.
const EVERY_MS = 5 * 60_000
const windowLabel = { five_hour: "5 horas", seven_day: "Semana" } as const
const shortLabel = { five_hour: "5h", seven_day: "sem." } as const
const accounts: Account[] = ["personal", "work"]

// On the board it is a quiet strip that hides on failure; as the Uso page it shows every state.
export function PlanUsageStrip({ page = false }: { page?: boolean }) {
  const [usage, setUsage] = useState<PlanUsage[]>([])
  const [status, setStatus] = useState<"loading" | "error" | "ready">("loading")
  const [attempt, setAttempt] = useState(0)
  const now = useNow()
  const mobile = useIsMobile()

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
  // The phone's board needs the room for the sessions: one line each, and the Uso page has the rest.
  if (!page && mobile)
    return (
      <section aria-label="Uso do plano">
        <Link href="/uso" className="flex min-h-11 flex-col justify-center gap-2">
          {shown.map((account) => (
            <span key={account} className="flex items-center gap-3 text-xs text-muted-foreground">
              <span className="w-16 shrink-0">
                <AccountTag account={account} />
              </span>
              {usage
                .filter((u) => u.account === account)
                .map((u) => (
                  <span key={u.window} className="flex min-w-0 flex-1 items-center gap-2">
                    {shortLabel[u.window]}
                    <Bar value={percentOf(u)} className="h-1 flex-1" />
                    <span className={cn("font-medium text-foreground tabular-nums", toneOf(percentOf(u)))}>
                      {percentOf(u)}%
                    </span>
                  </span>
                ))}
            </span>
          ))}
        </Link>
      </section>
    )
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

const percentOf = (usage: PlanUsage) => Math.min(100, Math.max(0, Math.round(usage.used_pct)))
const isFull = (value: number) => value >= 95
const isHigh = (value: number) => value >= 80
const toneOf = (value: number) =>
  isFull(value) ? "text-destructive" : isHigh(value) ? "text-warning-foreground" : undefined

function Bar({ value, className, ...props }: { value: number } & React.ComponentProps<"span">) {
  return (
    <span className={cn("block overflow-hidden rounded-full bg-muted", className)} {...props}>
      <span
        className={cn(
          "block h-full rounded-full",
          isFull(value) ? "bg-destructive" : isHigh(value) ? "bg-warning" : "bg-muted-foreground/50",
        )}
        style={{ width: `${value}%` }}
      />
    </span>
  )
}

function Meter({ usage, now }: { usage: PlanUsage; now: number }) {
  const value = percentOf(usage)
  return (
    <div className="space-y-1.5">
      <div className="flex items-baseline gap-2 text-sm">
        <span>{windowLabel[usage.window]}</span>
        <span className={cn("ml-auto font-medium tabular-nums", toneOf(value))}>{value}%</span>
      </div>
      <Bar
        value={value}
        role="meter"
        aria-label={`${windowLabel[usage.window]}: ${value}% usado`}
        aria-valuenow={value}
        aria-valuemin={0}
        aria-valuemax={100}
        className="h-1.5"
      />
      {usage.resets_at && <p className="text-xs text-muted-foreground">Renova {formatReset(usage.resets_at, now)}</p>}
    </div>
  )
}
