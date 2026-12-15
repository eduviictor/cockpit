"use client"

import { cn } from "cn"
import { BellIcon, BellOffIcon, BellRingIcon } from "lucide-react"
import { useEffect, useState } from "react"
import { toast } from "sonner"

import { Switch } from "@/components/ui/switch"
import { api } from "@/lib/api"

type State = "hidden" | "install" | "off" | "on" | "blocked"

function fromBase64Url(text: string) {
  const base64 = (text + "=".repeat((4 - (text.length % 4)) % 4)).replace(/-/g, "+").replace(/_/g, "/")
  return Uint8Array.from(atob(base64), (c) => c.charCodeAt(0))
}

function canPush() {
  return "serviceWorker" in navigator && "PushManager" in window && "Notification" in window
}

// iOS only offers push to the app opened from its Home Screen icon.
function iosOutsideHomeScreen() {
  const standalone =
    window.matchMedia("(display-mode: standalone)").matches ||
    (navigator as Navigator & { standalone?: boolean }).standalone === true
  return /iPhone|iPad|iPod/.test(navigator.userAgent) && !standalone
}

async function initialState(): Promise<{ state: State; key: string | null }> {
  const push = await api.pushKey().catch(() => null)
  if (!push) return { state: "hidden", key: null }
  if (!canPush()) return { state: iosOutsideHomeScreen() ? "install" : "hidden", key: null }
  if (Notification.permission === "denied") return { state: "blocked", key: push.key }
  const registration = await navigator.serviceWorker.register("/sw.js")
  const subscription = await registration.pushManager.getSubscription()
  return { state: subscription ? "on" : "off", key: push.key }
}

const copy: Record<Exclude<State, "hidden">, { icon: typeof BellIcon; title: string; hint: string }> = {
  install: { icon: BellIcon, title: "Notificações", hint: "Adicione à Tela de Início para receber avisos" },
  off: { icon: BellIcon, title: "Notificações", hint: "Avise quando uma sessão esperar você" },
  on: { icon: BellRingIcon, title: "Notificações", hint: "Ativadas neste aparelho" },
  blocked: { icon: BellOffIcon, title: "Notificações bloqueadas", hint: "Libere em Ajustes do iPhone, Notificações" },
}

export function NotificationsToggle() {
  const [state, setState] = useState<State>("hidden")
  const [key, setKey] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)

  useEffect(() => {
    let alive = true
    initialState()
      .then((found) => {
        if (!alive) return
        setState(found.state)
        setKey(found.key)
      })
      .catch(() => alive && setState("hidden"))
    return () => {
      alive = false
    }
  }, [])

  async function turnOn() {
    if (!key) return
    // First thing in the tap: iOS refuses the prompt once the gesture is gone.
    const permission = await Notification.requestPermission()
    if (permission === "denied") return setState("blocked")
    if (permission !== "granted") return
    const registration = await navigator.serviceWorker.ready
    const subscription = await registration.pushManager.subscribe({
      userVisibleOnly: true,
      applicationServerKey: fromBase64Url(key),
    })
    const { keys } = subscription.toJSON()
    await api.subscribePush({ endpoint: subscription.endpoint, p256dh: keys?.p256dh ?? "", auth: keys?.auth ?? "" })
    setState("on")
  }

  async function turnOff() {
    const registration = await navigator.serviceWorker.ready
    const subscription = await registration.pushManager.getSubscription()
    if (subscription) {
      await api.unsubscribePush(subscription.endpoint)
      await subscription.unsubscribe()
    }
    setState("off")
  }

  async function toggle(on: boolean) {
    setBusy(true)
    try {
      await (on ? turnOn() : turnOff())
    } catch {
      toast.error(on ? "Não deu para ativar. Tente de novo." : "Não deu para desativar. Tente de novo.")
    } finally {
      setBusy(false)
    }
  }

  if (state === "hidden") return null
  const { icon: Icon, title, hint } = copy[state]
  const switchable = state === "on" || state === "off"
  return (
    <label
      htmlFor={switchable ? "notifications" : undefined}
      className={cn(
        "flex min-h-11 w-full items-center gap-3 rounded-md px-2 py-1.5",
        switchable && "cursor-pointer",
        state === "off" && "bg-accent",
      )}
    >
      <Icon aria-hidden className="size-4 shrink-0 text-muted-foreground" />
      <span className="flex min-w-0 flex-1 flex-col">
        <span className="truncate text-sm">{title}</span>
        <span className="text-xs text-pretty text-muted-foreground">{hint}</span>
      </span>
      {switchable && (
        <Switch
          id="notifications"
          checked={state === "on"}
          disabled={busy}
          onCheckedChange={(on) => void toggle(on)}
          // The off track is bg-input, too faint over the bg-accent row in the light theme.
          className="data-unchecked:bg-muted-foreground/40 dark:data-unchecked:bg-input/80"
        />
      )}
    </label>
  )
}
