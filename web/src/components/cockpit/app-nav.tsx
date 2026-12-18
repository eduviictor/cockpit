"use client"

import { cn } from "cn"
import { GaugeIcon, LayoutDashboardIcon, PlusIcon, SettingsIcon } from "lucide-react"
import Link from "next/link"
import { usePathname } from "next/navigation"

import { BrandMark } from "@/components/brand-mark"
import { NotificationsToggle } from "@/components/cockpit/notifications-toggle"
import { VersionStatus } from "@/components/cockpit/version-status"
import { ThemeToggle } from "@/components/theme-toggle"
import { Button } from "@/components/ui/button"
import { useAgents } from "@/hooks/use-agents"

import { AgentsNav } from "./agents"

const itemClass = "flex min-h-10 items-center gap-2.5 rounded-md px-2.5 text-sm hover:bg-sidebar-accent"
const activeItemClass = "bg-sidebar-accent font-medium shadow-[inset_3px_0_0_var(--primary)]"

// The PC's left column, as in the Oficina: where to go. The sessions get their own column next to it.
export function AppNav({ onNew }: { onNew: () => void }) {
  const pathname = usePathname()
  const agents = useAgents()
  const onBoard = pathname === "/" || pathname.startsWith("/sessoes")
  const link = (href: string, label: string, icon: React.ReactNode, active: boolean) => (
    <Link href={href} aria-current={active ? "page" : undefined} className={cn(itemClass, active && activeItemClass)}>
      {icon}
      {label}
    </Link>
  )
  return (
    <nav
      aria-label="Menu"
      className="sticky top-0 hidden h-svh w-56 shrink-0 flex-col gap-1 overflow-y-auto border-r bg-sidebar px-2 py-4 text-sidebar-foreground md:flex"
    >
      <div className="px-2 pb-3">
        <BrandMark />
      </div>
      <Button className="mx-1 mb-3 justify-start" onClick={onNew}>
        <PlusIcon />
        Nova sessão
      </Button>
      {link("/", "Painel", <LayoutDashboardIcon className="size-4" />, onBoard)}
      {link("/uso", "Uso", <GaugeIcon className="size-4" />, pathname === "/uso")}
      <AgentsNav agents={agents} />
      <div className="mt-auto space-y-1 border-t pt-2">
        {link("/ajustes", "Ajustes", <SettingsIcon className="size-4" />, pathname === "/ajustes")}
        <NotificationsToggle />
        <div className="flex items-start gap-2 pl-2">
          <VersionStatus />
          <div className="ml-auto">
            <ThemeToggle />
          </div>
        </div>
      </div>
    </nav>
  )
}
