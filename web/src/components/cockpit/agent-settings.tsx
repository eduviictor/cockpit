"use client"

import { cn } from "cn"
import { PlusIcon, XIcon } from "lucide-react"
import { useEffect, useState } from "react"
import { toast } from "sonner"

import { ErrorState } from "@/components/app/states"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { Skeleton } from "@/components/ui/skeleton"
import { Switch } from "@/components/ui/switch"
import { Textarea } from "@/components/ui/textarea"
import {
  type AgentDetail,
  type AgentSettings,
  ApiError,
  api,
  type SettingsField,
  type SettingsSection,
  type SettingsValues,
} from "@/lib/api"

type Value = unknown
type Window = { start: string; end: string }

const WEEKDAYS = [
  { value: "mon", label: "seg" },
  { value: "tue", label: "ter" },
  { value: "wed", label: "qua" },
  { value: "thu", label: "qui" },
  { value: "fri", label: "sex" },
  { value: "sat", label: "sáb" },
  { value: "sun", label: "dom" },
]
const DEFAULT_WINDOW: Window = { start: "08:00", end: "18:00" }
// the switch is small; an invisible margin around it makes the touch target 44px
const SWITCH_TARGET = "relative after:absolute after:-inset-3 after:content-['']"

type Load = { status: "loading" } | { status: "error" } | { status: "ready"; settings: AgentSettings }

// The form an agent declares in its descriptor, drawn field by field from the type alone.
export function AgentSettingsForm({ agent }: { agent: AgentDetail }) {
  const [load, setLoad] = useState<Load>({ status: "loading" })
  const [attempt, setAttempt] = useState(0)

  useEffect(() => {
    let alive = true
    api.agentSettings(agent.id).then(
      (settings) => alive && setLoad({ status: "ready", settings }),
      () => alive && setLoad({ status: "error" }),
    )
    return () => {
      alive = false
    }
  }, [agent.id, attempt])

  const retry = () => {
    setLoad({ status: "loading" })
    setAttempt((n) => n + 1)
  }
  if (load.status === "loading") return <Skeleton aria-busy className="h-96 w-full max-w-2xl rounded-xl" />
  if (load.status === "error")
    return (
      <ErrorState
        title="Não deu para carregar as configurações"
        description="O cockpit não respondeu. Tente de novo em instantes."
        onRetry={retry}
      />
    )
  if (load.settings.unreadable)
    return (
      <ErrorState
        title="Não deu para ler o arquivo de configurações"
        description="Ele existe, mas o cockpit não conseguiu abrir. Veja o log no computador."
        onRetry={retry}
      />
    )
  return <SettingsEditor agent={agent} settings={load.settings} />
}

function SettingsEditor({ agent, settings }: { agent: AgentDetail; settings: AgentSettings }) {
  const [values, setValues] = useState<SettingsValues>(settings.values)
  const [saved, setSaved] = useState(JSON.stringify(settings.values))
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const changed = JSON.stringify(values) !== saved

  const setField = (section: string, key: string, value: Value) =>
    setValues((current) => ({ ...current, [section]: { ...current[section], [key]: value } }))

  const save = async () => {
    setSaving(true)
    setError(null)
    try {
      await api.saveSettings(agent.id, values)
      setSaved(JSON.stringify(values))
      toast.success("Configurações salvas")
    } catch (caught) {
      setError(
        caught instanceof ApiError && caught.code === "invalid_settings"
          ? `Revise o campo ${fieldName(settings.sections, caught.field)}.`
          : "Não salvou. Tente de novo.",
      )
    } finally {
      setSaving(false)
    }
  }

  return (
    <div className="max-w-2xl space-y-6">
      {settings.sections.map((section) => (
        <SectionBlock
          key={section.key}
          section={section}
          values={values[section.key] ?? {}}
          onChange={(key, value) => setField(section.key, key, value)}
        />
      ))}
      <div className="flex flex-wrap items-center justify-end gap-3 max-md:flex-col-reverse max-md:items-stretch">
        <p aria-live="polite" className="text-sm max-md:text-center">
          {error ? (
            <span className="text-destructive">{error}</span>
          ) : changed ? (
            <span className="text-warning-foreground">Alterações não salvas</span>
          ) : null}
        </p>
        <Button onClick={save} disabled={!changed || saving} className="max-md:h-11 max-md:w-full">
          {saving ? "Salvando..." : "Salvar configurações"}
        </Button>
      </div>
      <p className="text-sm text-muted-foreground">
        {agent.name} usa as configurações novas na próxima rodada (até {agent.interval_minutes} min).
      </p>
    </div>
  )
}

function SectionBlock({
  section,
  values,
  onChange,
}: {
  section: SettingsSection
  values: Record<string, Value>
  onChange: (key: string, value: Value) => void
}) {
  const enabled = values.enabled !== false
  const titleId = `settings-${section.key}`
  return (
    <section aria-labelledby={titleId} className="space-y-2">
      {!section.source && (
        <div>
          <h2 id={titleId} className="text-sm font-semibold text-muted-foreground">
            {section.title}
          </h2>
          {section.help && <p className="text-sm text-muted-foreground">{section.help}</p>}
        </div>
      )}
      <div className="divide-y overflow-hidden rounded-xl border bg-card">
        {section.source && (
          <div className="flex min-h-14 items-center justify-between gap-3 px-4 py-2">
            <div>
              <h2 id={titleId} className="text-base font-semibold">
                {section.title}
              </h2>
              {section.help && <p className="text-sm text-muted-foreground">{section.help}</p>}
            </div>
            <Switch
              className={SWITCH_TARGET}
              checked={enabled}
              onCheckedChange={(on) => onChange("enabled", on)}
              aria-label={`${section.title} ${enabled ? "ligado" : "desligado"}`}
            />
          </div>
        )}
        {(!section.source || enabled) &&
          section.fields.map((field) => (
            <div key={field.key} className="space-y-2 px-4 py-4">
              <FieldControl
                field={field}
                id={`${section.key}-${field.key}`}
                value={values[field.key]}
                onChange={(v) => onChange(field.key, v)}
              />
            </div>
          ))}
      </div>
    </section>
  )
}

function FieldLabel({ field, id }: { field: SettingsField; id: string }) {
  return (
    <div>
      <label htmlFor={id} id={`${id}-label`} className="text-sm font-medium">
        {field.label}
      </label>
      {field.help && <p className="text-sm text-muted-foreground">{field.help}</p>}
    </div>
  )
}

function FieldControl({
  field,
  id,
  value,
  onChange,
}: {
  field: SettingsField
  id: string
  value: Value
  onChange: (value: Value) => void
}) {
  if (field.type === "toggle")
    return (
      <div className="flex min-h-11 items-center justify-between gap-3">
        <FieldLabel field={field} id={id} />
        <Switch id={id} className={SWITCH_TARGET} checked={value === true} onCheckedChange={(on) => onChange(on)} />
      </div>
    )
  if (field.type === "time_window") return <TimeWindowField field={field} id={id} value={value} onChange={onChange} />
  return (
    <>
      <FieldLabel field={field} id={id} />
      <FieldInput field={field} id={id} value={value} onChange={onChange} />
    </>
  )
}

function FieldInput({
  field,
  id,
  value,
  onChange,
}: {
  field: SettingsField
  id: string
  value: Value
  onChange: (value: Value) => void
}) {
  switch (field.type) {
    case "text":
      return <Input id={id} value={asText(value)} onChange={(e) => onChange(e.target.value)} className="text-base" />
    case "longtext":
      return (
        <Textarea
          id={id}
          value={asText(value)}
          onChange={(e) => onChange(e.target.value)}
          className="min-h-20 text-base"
        />
      )
    case "number":
      return (
        <Input
          id={id}
          type="number"
          min={field.min}
          max={field.max}
          value={typeof value === "number" ? value : ""}
          onChange={(e) => onChange(e.target.value === "" ? null : Number(e.target.value))}
          className="max-w-40 text-base"
        />
      )
    case "choice":
      return (
        <Pills
          id={id}
          options={field.options ?? []}
          selected={typeof value === "string" ? [value] : []}
          onToggle={(v) => onChange(v)}
          single
        />
      )
    case "multi":
      return (
        <Pills id={id} options={field.options ?? []} selected={asList(value)} onToggle={toggleIn(value, onChange)} />
      )
    case "weekdays":
      return <Pills id={id} options={WEEKDAYS} selected={asList(value)} onToggle={toggleIn(value, onChange)} />
    case "tags":
      return <TagsField id={id} value={asList(value)} onChange={onChange} />
    case "list":
      return <ListField field={field} id={id} value={value} onChange={onChange} />
    default:
      return null
  }
}

function TimeWindowField({
  field,
  id,
  value,
  onChange,
}: {
  field: SettingsField
  id: string
  value: Value
  onChange: (value: Value) => void
}) {
  const window = asWindow(value)
  const on = window !== null || !field.optional
  const shown = window ?? DEFAULT_WINDOW
  return (
    <>
      <div className="flex min-h-11 items-center justify-between gap-3">
        <FieldLabel field={field} id={`${id}-start`} />
        {field.optional && (
          <Switch
            className={SWITCH_TARGET}
            checked={on}
            onCheckedChange={(next) => onChange(next ? DEFAULT_WINDOW : null)}
            aria-label={`${field.label} ${on ? "ligado" : "desligado"}`}
          />
        )}
      </div>
      {on && (
        <div className="flex items-center gap-2 text-sm text-muted-foreground">
          das
          <Input
            id={`${id}-start`}
            inputMode="numeric"
            pattern="[0-2][0-9]:[0-5][0-9]"
            maxLength={5}
            placeholder="08:00"
            aria-label={`${field.label}: início`}
            value={shown.start}
            onChange={(e) => onChange({ ...shown, start: e.target.value })}
            className="w-24 text-center text-base text-foreground tabular-nums"
          />
          às
          <Input
            inputMode="numeric"
            pattern="[0-2][0-9]:[0-5][0-9]"
            maxLength={5}
            placeholder="08:00"
            aria-label={`${field.label}: fim`}
            value={shown.end}
            onChange={(e) => onChange({ ...shown, end: e.target.value })}
            className="w-24 text-center text-base text-foreground tabular-nums"
          />
        </div>
      )}
    </>
  )
}

function Pills({
  id,
  options,
  selected,
  onToggle,
  single = false,
}: {
  id: string
  options: { value: string; label: string }[]
  selected: string[]
  onToggle: (value: string) => void
  single?: boolean
}) {
  return (
    <div role="group" aria-labelledby={`${id}-label`} className="flex flex-wrap gap-2">
      {options.map((option) => {
        const on = selected.includes(option.value)
        return (
          <button
            key={option.value}
            type="button"
            aria-pressed={on}
            onClick={() => onToggle(option.value)}
            className={cn(
              "min-h-11 rounded-full border px-4 text-sm text-muted-foreground md:min-h-9",
              on && "border-primary bg-primary/10 font-medium text-foreground",
              single && on && "pointer-events-none",
            )}
          >
            {option.label}
          </button>
        )
      })}
    </div>
  )
}

function TagsField({ id, value, onChange }: { id: string; value: string[]; onChange: (value: Value) => void }) {
  const [draft, setDraft] = useState("")
  const add = () => {
    const tag = draft.trim()
    if (tag && !value.includes(tag)) onChange([...value, tag])
    setDraft("")
  }
  return (
    <div className="space-y-2">
      {value.length > 0 && (
        <ul className="flex flex-wrap gap-2">
          {value.map((tag) => (
            <li key={tag} className="inline-flex items-center gap-1 rounded-md bg-muted py-1 pr-1 pl-2.5 text-sm">
              {tag}
              <Button
                variant="ghost"
                size="icon"
                className="size-7"
                aria-label={`Tirar ${tag}`}
                onClick={() => onChange(value.filter((t) => t !== tag))}
              >
                <XIcon />
              </Button>
            </li>
          ))}
        </ul>
      )}
      <div className="flex gap-2">
        <Input
          id={id}
          value={draft}
          onChange={(e) => setDraft(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter") {
              e.preventDefault()
              add()
            }
          }}
          placeholder="Digite e tecle Enter"
          className="text-base"
        />
        <Button variant="outline" onClick={add} disabled={!draft.trim()} className="max-md:h-11">
          Adicionar
        </Button>
      </div>
    </div>
  )
}

function ListField({
  field,
  id,
  value,
  onChange,
}: {
  field: SettingsField
  id: string
  value: Value
  onChange: (value: Value) => void
}) {
  const items = Array.isArray(value) ? (value as Record<string, Value>[]) : []
  const fields = field.item ?? []
  const setItem = (index: number, key: string, next: Value) =>
    onChange(items.map((item, i) => (i === index ? { ...item, [key]: next } : item)))
  return (
    <div className="space-y-3">
      {items.map((item, index) => (
        <div key={index} className="space-y-3 rounded-lg border bg-background p-3">
          <div className="flex justify-end">
            <Button
              variant="outline"
              size="sm"
              className="max-md:h-11"
              onClick={() => onChange(items.filter((_, i) => i !== index))}
            >
              Remover
            </Button>
          </div>
          {fields.map((sub) => (
            <div key={sub.key} className="space-y-2">
              <FieldControl
                field={sub}
                id={`${id}-${index}-${sub.key}`}
                value={item[sub.key]}
                onChange={(next) => setItem(index, sub.key, next)}
              />
            </div>
          ))}
        </div>
      ))}
      <Button
        variant="outline"
        className="border-dashed max-md:h-11"
        onClick={() => onChange([...items, blankItem(fields)])}
      >
        <PlusIcon />
        Adicionar
      </Button>
    </div>
  )
}

const asText = (value: Value) => (typeof value === "string" ? value : "")
const asList = (value: Value) => (Array.isArray(value) ? value.filter((v): v is string => typeof v === "string") : [])
const asWindow = (value: Value): Window | null =>
  value && typeof value === "object" && "start" in value && "end" in value ? (value as Window) : null

const toggleIn = (value: Value, onChange: (value: Value) => void) => (option: string) => {
  const list = asList(value)
  onChange(list.includes(option) ? list.filter((v) => v !== option) : [...list, option])
}

function blankItem(fields: SettingsField[]): Record<string, Value> {
  const blank: Record<string, Value> = {}
  for (const field of fields) {
    if (field.type === "text" || field.type === "longtext") blank[field.key] = ""
    else if (field.type === "multi" || field.type === "weekdays" || field.type === "tags") blank[field.key] = []
    else if (field.type === "toggle") blank[field.key] = false
  }
  return blank
}

// "email.folders.0.name" → "Pastas › Nome (item 1)", so the person finds what the server refused.
function fieldName(sections: SettingsSection[], path?: string): string {
  if (!path) return "destacado"
  const [sectionKey, fieldKey, index, subKey] = path.split(".")
  const field = sections.find((s) => s.key === sectionKey)?.fields.find((f) => f.key === fieldKey)
  if (!field) return `“${path}”`
  const sub = subKey ? field.item?.find((f) => f.key === subKey) : undefined
  const position = index !== undefined && /^\d+$/.test(index) ? ` (item ${Number(index) + 1})` : ""
  return `“${sub ? `${field.label} › ${sub.label}` : field.label}”${position}`
}
