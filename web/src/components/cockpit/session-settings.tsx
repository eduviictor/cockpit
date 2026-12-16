"use client"

import { cn } from "cn"
import {
  ChevronDownIcon,
  CpuIcon,
  GaugeIcon,
  type LucideIcon,
  NotebookPenIcon,
  PencilIcon,
  ShieldIcon,
  ZapIcon,
} from "lucide-react"
import { toast } from "sonner"

import { Button } from "@/components/ui/button"
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuRadioGroup,
  DropdownMenuRadioItem,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu"
import { useIsMobile } from "@/hooks/use-mobile"
import { api, type Effort, type ModelChoice, type PermissionMode, type Session } from "@/lib/api"

import { CommandsMenu } from "./commands-menu"

// `short` is for the phone menu, where four modes share one row.
type Option<T> = { value: T; label: string; short?: string; hint: string; icon?: LucideIcon }

export const modes: Option<PermissionMode>[] = [
  {
    value: "default",
    label: "Pedir permissão",
    short: "Pedir",
    hint: "Pergunta antes de editar ou rodar comandos",
    icon: ShieldIcon,
  },
  {
    value: "acceptEdits",
    label: "Aceitar edições",
    short: "Edições",
    hint: "Edita sozinho, pergunta nos comandos",
    icon: PencilIcon,
  },
  { value: "plan", label: "Planejar", hint: "Só planeja, não altera nada até você aprovar", icon: NotebookPenIcon },
  { value: "auto", label: "Auto", hint: "O Claude decide sozinho o que é seguro", icon: ZapIcon },
]

export const models: Option<ModelChoice | "default">[] = [
  { value: "default", label: "Padrão", hint: "O da sua conta" },
  { value: "opus", label: "Opus", hint: "Mais capaz, mais lento" },
  { value: "sonnet", label: "Sonnet", hint: "Equilibrado" },
  { value: "haiku", label: "Haiku", hint: "Mais rápido e barato" },
]

export const efforts: Option<Effort | "default">[] = [
  { value: "default", label: "Padrão", hint: "O do modelo" },
  { value: "low", label: "Baixo", hint: "Responde rápido, pensa pouco" },
  { value: "medium", label: "Médio", hint: "Equilibrado" },
  { value: "high", label: "Alto", hint: "Pensa mais antes de agir" },
  { value: "xhigh", label: "Extra alto", hint: "Para problemas difíceis" },
  { value: "max", label: "Máximo", hint: "Pensa o máximo. Mais lento" },
]

const chipClass: Record<PermissionMode, string> = {
  default: "",
  acceptEdits: "bg-accent",
  plan: "bg-accent",
  // The one mode that acts without asking stands out.
  // Text stays foreground: warning-colored text fails contrast on the light theme.
  auto: "border-warning/60 bg-warning/10 hover:bg-warning/15",
}

// One place for changing a session's settings: the composer's pickers and the phone's session menu share it.
export function useSettingChanges(session: Session, onChange: (session: Session) => void) {
  const mode = modes.find((m) => m.value === session.permission_mode) ?? modes[0]
  const model = models.find((m) => m.value === (session.model ?? "default")) ?? models[0]
  const effort = efforts.find((e) => e.value === (session.effort ?? "default")) ?? efforts[0]
  const isOpen = session.status === "running" || session.status === "waiting"
  const later = isOpen ? "" : ". Vale quando retomar"

  async function changeMode(value: string) {
    const next = modes.find((m) => m.value === value)
    if (!next || next.value === session.permission_mode) return
    try {
      onChange(await api.changeMode(session.id, next.value))
      toast.success(`Modo: ${next.label}${later}`)
    } catch {
      toast.error("Não deu para trocar o modo. Tente de novo.")
    }
  }

  async function changeModel(value: string) {
    const next = models.find((m) => m.value === value)
    if (!next || next.value === model.value) return
    try {
      onChange(await api.changeModel(session.id, next.value === "default" ? null : next.value))
      toast.success(`Modelo: ${next.label}${later}`)
    } catch {
      toast.error("Não deu para trocar o modelo. Tente de novo.")
    }
  }

  async function changeEffort(value: string) {
    const next = efforts.find((e) => e.value === value)
    if (!next || next.value === effort.value) return
    try {
      onChange(await api.changeEffort(session.id, next.value === "default" ? null : next.value))
      toast.success(`Esforço: ${next.label}${later}`)
    } catch {
      toast.error("Não deu para trocar o esforço. Tente de novo.")
    }
  }

  return { mode, model, effort, changeMode, changeModel, changeEffort }
}

export function SessionSettings({
  session,
  onChange,
  onCommand,
  id,
  children,
}: {
  session: Session
  onChange: (session: Session) => void
  onCommand?: (command: string, typeMore: boolean) => void
  id?: string
  // Comes first in the row, as the attach button in the composer's options.
  children?: React.ReactNode
}) {
  const { mode, model, effort, changeMode, changeModel, changeEffort } = useSettingChanges(session, onChange)

  const mobile = useIsMobile()
  const ModeIcon = mode.icon ?? ShieldIcon
  return (
    <div id={id} className="flex w-full flex-wrap gap-2">
      {children}
      {!mobile && (
        <>
          <Picker
            label="Modo"
            options={modes}
            value={mode.value}
            onSelect={changeMode}
            className={chipClass[mode.value]}
          >
            {session.permission_mode === "auto" ? (
              <span aria-hidden className="size-2 shrink-0 rounded-full bg-warning" />
            ) : (
              <ModeIcon aria-hidden />
            )}
            {mode.label}
          </Picker>
          <Picker label="Modelo" options={models} value={model.value} onSelect={changeModel}>
            <CpuIcon aria-hidden />
            Modelo: {model.label}
          </Picker>
          <Picker label="Esforço" options={efforts} value={effort.value} onSelect={changeEffort}>
            <GaugeIcon aria-hidden />
            Esforço: {effort.label}
          </Picker>
        </>
      )}
      {onCommand && <CommandsMenu session={session} onCommand={onCommand} />}
    </div>
  )
}

function Picker<T extends string>({
  label,
  options,
  value,
  onSelect,
  className,
  children,
}: {
  label: string
  options: Option<T>[]
  value: T
  onSelect: (value: string) => void
  className?: string
  children: React.ReactNode
}) {
  return (
    <DropdownMenu>
      <DropdownMenuTrigger asChild>
        <Button
          type="button"
          variant="outline"
          size="sm"
          aria-label={`${label}: ${options.find((o) => o.value === value)?.label}`}
          className={cn("h-8 gap-1.5 whitespace-nowrap", className)}
        >
          {children}
          <ChevronDownIcon aria-hidden className="opacity-60" />
        </Button>
      </DropdownMenuTrigger>
      <DropdownMenuContent side="top" align="start" className="w-72">
        <DropdownMenuRadioGroup value={value} onValueChange={onSelect}>
          {options.map((option) => (
            <DropdownMenuRadioItem key={option.value} value={option.value} className="min-h-12 py-1.5">
              <span className="flex flex-col">
                <span>{option.label}</span>
                <span className="text-xs text-muted-foreground">{option.hint}</span>
              </span>
            </DropdownMenuRadioItem>
          ))}
        </DropdownMenuRadioGroup>
      </DropdownMenuContent>
    </DropdownMenu>
  )
}
