"use client"

import { cn } from "cn"
import { BotIcon, ChevronRightIcon, LoaderCircleIcon, TerminalIcon } from "lucide-react"
import { useEffect, useState } from "react"

import type { BackgroundTask } from "@/lib/api"
import { formatWaited } from "@/lib/format"

const icons = { shell: TerminalIcon, agent: BotIcon, other: LoaderCircleIcon } as const
const kinds = { shell: "Shell", agent: "Subagente", other: "Tarefa" } as const

// What the CLI runs beside the conversation, read-only, as the terminal shows it.
export function BackgroundTasks({ tasks }: { tasks: BackgroundTask[] }) {
  // Folded to one line: the conversation needs the room more than the list does.
  const [open, setOpen] = useState(false)
  const [now, setNow] = useState(() => Date.now())
  useEffect(() => {
    if (tasks.length === 0) return
    const timer = setInterval(() => setNow(Date.now()), 30_000)
    return () => clearInterval(timer)
  }, [tasks.length])

  if (tasks.length === 0) return null
  return (
    <section aria-label="Em segundo plano" className="w-full min-w-0 basis-full space-y-1">
      <h2 className="text-xs font-medium text-muted-foreground">
        <button
          type="button"
          aria-expanded={open}
          onClick={() => setOpen((v) => !v)}
          className="relative inline-flex items-center gap-1 after:absolute after:-inset-x-1 after:-inset-y-3"
        >
          {tasks.length === 1 ? "1 rodando em segundo plano" : `${tasks.length} rodando em segundo plano`}
          <ChevronRightIcon
            aria-hidden
            className={cn("size-4 transition-transform motion-reduce:transition-none", open && "rotate-90")}
          />
        </button>
      </h2>
      <ul hidden={!open} className="max-h-24 space-y-1 overflow-y-auto">
        {tasks.map((task) => {
          const Icon = icons[task.kind]
          return (
            <li key={task.id} className="flex min-w-0 items-center gap-2 text-xs">
              <Icon aria-label={kinds[task.kind]} className="size-3.5 shrink-0 text-muted-foreground" />
              <span className="min-w-0 truncate">{task.description}</span>
              <span className="ml-auto shrink-0 text-muted-foreground tabular-nums">
                {formatWaited(task.started_at, now)}
              </span>
            </li>
          )
        })}
      </ul>
    </section>
  )
}
