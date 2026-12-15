"use client"

import { LoaderCircleIcon, SquareIcon, TerminalIcon } from "lucide-react"
import { useEffect, useRef } from "react"

import { Button } from "@/components/ui/button"
import { useNow } from "@/hooks/use-sessions"
import type { ChatEntry } from "@/lib/api"
import { formatElapsed } from "@/lib/format"

/** A message starting with "!" runs in the session's folder, as in the terminal. */
export const commandOf = (text: string) => (text.startsWith("!") ? text.slice(1).trim() : null)

function Outcome({ entry, onStop }: { entry: ChatEntry; onStop?: () => void }) {
  const now = useNow(1000)
  const run = entry.run
  if (!run) return null
  if (run.running)
    return (
      <>
        <LoaderCircleIcon aria-hidden className="size-4 shrink-0 animate-spin motion-reduce:animate-none" />
        <span className="shrink-0 text-xs text-muted-foreground tabular-nums">{formatElapsed(entry.at, now)}</span>
        {onStop && (
          <Button
            type="button"
            variant="outline"
            size="sm"
            className="h-11 shrink-0 gap-1.5 md:h-8"
            aria-label={`Parar ${entry.text}`}
            onClick={onStop}
          >
            <SquareIcon aria-hidden />
            Parar
          </Button>
        )}
      </>
    )
  if (run.stopped) return <span className="shrink-0 text-xs text-muted-foreground">Parado</span>
  if (run.exit_code === 0)
    return (
      <span className="inline-flex shrink-0 items-center gap-1.5 text-xs text-muted-foreground">
        <span aria-hidden className="size-1.5 rounded-full bg-success" />
        Terminou
      </span>
    )
  if (run.exit_code != null)
    return (
      <span className="inline-flex shrink-0 items-center gap-1.5 text-xs text-destructive">
        <span aria-hidden className="size-1.5 rounded-full bg-destructive" />
        Falhou (código {run.exit_code})
      </span>
    )
  return null
}

export function CommandRun({ entry, onStop }: { entry: ChatEntry; onStop?: () => void }) {
  const output = useRef<HTMLPreElement>(null)
  const running = entry.run?.running ?? false
  // Follow new lines while running, unless the reader scrolled up in the output.
  const follow = useRef(true)
  useEffect(() => {
    const el = output.current
    if (el && running && follow.current) el.scrollTop = el.scrollHeight
  }, [entry.detail, running])

  return (
    <section aria-label={`Comando ${entry.text}`} className="rounded-lg border bg-card">
      <div className="flex min-h-11 items-center gap-2 px-3 py-1.5">
        <TerminalIcon aria-hidden className="size-4 shrink-0 text-muted-foreground" />
        <code className="min-w-0 flex-1 truncate font-mono text-xs">{entry.text}</code>
        <Outcome entry={entry} onStop={onStop} />
      </div>
      {entry.detail ? (
        <pre
          ref={output}
          onScroll={(event) => {
            const el = event.currentTarget
            follow.current = el.scrollHeight - el.scrollTop - el.clientHeight < 24
          }}
          className="max-h-64 overflow-auto overscroll-contain border-t px-3 py-2 font-mono text-xs [overflow-wrap:anywhere] whitespace-pre-wrap"
        >
          {entry.detail}
        </pre>
      ) : (
        running && <p className="border-t px-3 py-2 text-xs text-muted-foreground">Sem saída ainda.</p>
      )}
    </section>
  )
}
