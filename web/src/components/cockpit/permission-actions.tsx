"use client"

import { useState } from "react"
import { toast } from "sonner"

import { Button } from "@/components/ui/button"
import { api, ApiError, PLAN_TOOL, type Session } from "@/lib/api"

const failure: Record<string, string> = {
  stale_permission: "Esse pedido já foi respondido.",
  unreachable: "O cockpit não respondeu. Confira se o servidor está rodando.",
}

export function PermissionActions({
  session,
  onChange,
  size = "default",
  onDeny,
}: {
  session: Session
  onChange: (session: Session) => void
  size?: "default" | "lg"
  onDeny?: () => void
}) {
  const [armed, setArmed] = useState(false)
  const [busy, setBusy] = useState(false)
  const pending = session.pending
  if (!pending) return null

  async function answer(allow: boolean, remember = false) {
    if (!pending) return
    if (allow && pending.dangerous && !armed) {
      setArmed(true)
      return
    }
    setBusy(true)
    try {
      onChange(await api.answer(session.id, pending.id, allow, allow && pending.dangerous, remember))
      if (!allow) onDeny?.()
      if (remember) {
        const more = pending.rules.length > 2 ? ` +${pending.rules.length - 2}` : ""
        toast.success(`Liberado até fechar a sessão: ${pending.rules.slice(0, 2).join(", ")}${more}`)
      }
    } catch (error) {
      const code = error instanceof ApiError ? error.code : "unreachable"
      toast.error(failure[code] ?? "Não deu para responder. Tente de novo.")
    } finally {
      setBusy(false)
      setArmed(false)
    }
  }

  // Denying a plan keeps Claude planning, so the words say what happens.
  const plan = pending.tool === PLAN_TOOL
  const rules = pending.dangerous ? [] : pending.rules
  return (
    <div className="space-y-3">
      <div className="flex gap-2">
        <Button variant="outline" size={size} className="flex-1" disabled={busy} onClick={() => answer(false)}>
          {plan ? "Pedir mudanças" : "Negar"}
        </Button>
        <Button
          size={size}
          variant={armed || session.pending?.dangerous ? "destructive" : "default"}
          className="flex-1"
          disabled={busy}
          onClick={() => answer(true)}
        >
          {plan ? "Aprovar plano" : armed ? "Permitir mesmo assim" : "Permitir"}
        </Button>
      </div>
      {rules.length > 0 && (
        <div className="space-y-1">
          <Button
            variant="ghost"
            size={size}
            className="w-full whitespace-nowrap"
            disabled={busy}
            onClick={() => answer(true, true)}
          >
            Permitir sempre nesta sessão
          </Button>
          <div className="text-center text-xs text-muted-foreground">
            <p>Vale para:</p>
            {rules.slice(0, 2).map((rule) => (
              <code key={rule} className="block font-mono [overflow-wrap:anywhere]">
                {rule}
              </code>
            ))}
            {rules.length > 2 && <p>+{rules.length - 2}</p>}
          </div>
        </div>
      )}
    </div>
  )
}
