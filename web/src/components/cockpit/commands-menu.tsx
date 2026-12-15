"use client"

import { LoaderCircleIcon, SquareSlashIcon } from "lucide-react"
import { useState } from "react"

import { Button } from "@/components/ui/button"
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuGroup,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu"
import { api, type Changes, type Session } from "@/lib/api"

import { McpSheet, useRestart } from "./mcp-sheet"
import { hasWorkToMerge, MERGE_GO_AHEAD } from "./work-status"

type Command = { command: string; label: string; hint: string; typeMore?: boolean }

// The slash commands worth a tap; the rest stay a "/" away in the box.
const sessionCommands: Command[] = [
  { command: "compact", label: "Compactar conversa", hint: "Resume o histórico e libera contexto" },
  { command: "recap", label: "Resumo", hint: "Onde a sessão está e o que falta" },
  { command: "context", label: "Ver contexto", hint: "O que ocupa a janela de contexto" },
]

const reviewCommands: Command[] = [
  { command: "code-review", label: "Revisar as mudanças", hint: "Procura bugs no que mudou" },
  { command: "code-review", label: "Revisar outro alvo", hint: "Escreva o PR, a branch ou o arquivo", typeMore: true },
  { command: "simplify", label: "Simplificar", hint: "Limpa e enxuga o que mudou" },
  { command: "security-review", label: "Revisão de segurança", hint: "Procura brechas nas mudanças" },
]

export function CommandsMenu({
  session,
  onCommand,
}: {
  session: Session
  onCommand: (command: string, typeMore: boolean) => void
}) {
  const [changes, setChanges] = useState<Changes | null>(null)
  const [mcpOpen, setMcpOpen] = useState(false)
  const restart = useRestart(session)
  const pr = changes?.pr?.state === "OPEN" ? changes.pr.number : null
  // A session that has not reported its commands yet offers them all; the CLI answers if one is missing.
  const has = (c: Command) => session.commands.length === 0 || session.commands.includes(c.command)
  const percent = session.context_percent

  const item = (c: Command, label = c.label, hint = c.hint, text = `/${c.command}`) => (
    <DropdownMenuItem
      key={label}
      className="min-h-12 py-1.5"
      onSelect={() => onCommand(c.typeMore ? `${text} ` : text, Boolean(c.typeMore))}
    >
      <span className="flex flex-col">
        <span>{label}</span>
        <span className="text-xs text-muted-foreground">{hint}</span>
      </span>
    </DropdownMenuItem>
  )

  const action = (label: string, hint: string, onSelect: () => void, busy = false) => (
    <DropdownMenuItem key={label} className="min-h-12 py-1.5" disabled={busy} onSelect={onSelect}>
      <span className="flex min-w-0 flex-col">
        <span className="flex items-center gap-1.5">
          {label}
          {busy && <LoaderCircleIcon className="size-3.5 animate-spin" aria-hidden />}
        </span>
        <span className="truncate text-xs text-muted-foreground">{hint}</span>
      </span>
    </DropdownMenuItem>
  )

  return (
    <>
      <DropdownMenu
        onOpenChange={(open) => {
          if (!open) return
          setChanges(null)
          api.changes(session.id).then(setChanges, () => setChanges(null))
        }}
      >
        <DropdownMenuTrigger asChild>
          <Button
            type="button"
            variant="outline"
            size="sm"
            aria-label="Comandos"
            className="h-11 min-w-11 gap-1.5 whitespace-nowrap sm:h-8"
          >
            <SquareSlashIcon aria-hidden />
            <span className="max-sm:hidden">Comandos</span>
          </Button>
        </DropdownMenuTrigger>
        <DropdownMenuContent side="top" align="end" collisionPadding={12} className="w-72">
          {changes && hasWorkToMerge(changes) && (
            <DropdownMenuGroup>
              <DropdownMenuLabel>Merge</DropdownMenuLabel>
              <DropdownMenuItem className="min-h-12 py-1.5" onSelect={() => onCommand(MERGE_GO_AHEAD, false)}>
                <span className="flex flex-col">
                  <span>Liberar merge</span>
                  <span className="text-xs text-muted-foreground">Avisa que pode ir mergeando com o CI verde</span>
                </span>
              </DropdownMenuItem>
              <DropdownMenuSeparator />
            </DropdownMenuGroup>
          )}
          <DropdownMenuGroup>
            <DropdownMenuLabel>Sessão</DropdownMenuLabel>
            {action("Reiniciar sessão", "Recarrega os MCPs; a conversa continua", restart.start, restart.busy)}
            {action("Ver MCPs", "Estado de cada servidor", () => setMcpOpen(true))}
            {sessionCommands
              .filter(has)
              .map((c) =>
                c.command === "compact" && percent !== null
                  ? item(c, c.label, `Contexto em ${Math.round(percent)}%. ${c.hint}`)
                  : item(c),
              )}
          </DropdownMenuGroup>
          <DropdownMenuSeparator />
          <DropdownMenuGroup>
            <DropdownMenuLabel>Revisão</DropdownMenuLabel>
            {reviewCommands
              .filter(has)
              .map((c) =>
                c.command === "code-review" && !c.typeMore && pr !== null
                  ? [item(c), item(c, `Revisar o PR #${pr}`, "Revisa o PR aberto desta branch", `/code-review ${pr}`)]
                  : item(c),
              )}
          </DropdownMenuGroup>
        </DropdownMenuContent>
      </DropdownMenu>
      <McpSheet session={session} open={mcpOpen} onOpenChange={setMcpOpen} />
      {restart.dialog}
    </>
  )
}
