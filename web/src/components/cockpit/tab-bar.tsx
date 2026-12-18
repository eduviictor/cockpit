"use client"

import { cn } from "cn"
import { GaugeIcon, LayoutDashboardIcon, ListIcon, PlusIcon, SettingsIcon } from "lucide-react"
import Link from "next/link"
import { usePathname } from "next/navigation"

const tabs = [
  { href: "/", label: "Painel", icon: LayoutDashboardIcon },
  { href: "/sessoes", label: "Sessões", icon: ListIcon },
  { href: "/uso", label: "Uso", icon: GaugeIcon },
  { href: "/ajustes", label: "Ajustes", icon: SettingsIcon },
]

export function TabBar({ waiting, onNew }: { waiting: number; onNew: () => void }) {
  const pathname = usePathname()
  const tab = (item: (typeof tabs)[number]) => {
    // the agents live under Ajustes on the phone, so their pages keep that tab lit
    const active = pathname === item.href || (item.href === "/ajustes" && pathname.startsWith("/agentes"))
    return (
      <Link
        key={item.href}
        href={item.href}
        aria-current={active ? "page" : undefined}
        aria-label={item.href === "/" && waiting > 0 ? `${item.label}, ${waiting} esperando você` : undefined}
        className={cn(
          "relative flex min-h-11 flex-col items-center gap-0.5 text-[10.5px] font-medium",
          active ? "text-primary" : "text-muted-foreground",
        )}
      >
        <item.icon aria-hidden className="size-6" />
        {item.label}
        {item.href === "/" && waiting > 0 && (
          <span
            aria-hidden
            className="absolute -top-1 left-[54%] rounded-full bg-warning px-1.5 text-[10px] font-bold text-foreground tabular-nums dark:text-background"
          >
            {waiting}
          </span>
        )}
      </Link>
    )
  }
  return (
    <nav
      aria-label="Navegação"
      className="fixed inset-x-0 bottom-0 z-20 grid grid-cols-5 items-start border-t bg-background/90 px-1.5 pt-2 pb-[max(0.5rem,env(safe-area-inset-bottom))] backdrop-blur md:hidden"
    >
      {tab(tabs[0])}
      {tab(tabs[1])}
      <button
        type="button"
        aria-label="Nova sessão"
        onClick={onNew}
        className="mx-auto -mt-1 grid size-12 place-items-center rounded-2xl bg-primary text-primary-foreground"
      >
        <PlusIcon aria-hidden className="size-6" />
      </button>
      {tab(tabs[2])}
      {tab(tabs[3])}
    </nav>
  )
}
