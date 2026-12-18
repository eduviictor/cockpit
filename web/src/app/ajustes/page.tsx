import { Suspense } from "react"

import { AgentsSettingsLink } from "@/components/cockpit/agents-screens"
import { NotificationsToggle } from "@/components/cockpit/notifications-toggle"
import { TabPage } from "@/components/cockpit/tab-page"
import { VersionStatus } from "@/components/cockpit/version-status"
import { ThemeToggle } from "@/components/theme-toggle"

export default function SettingsPage() {
  return (
    <Suspense>
      <TabPage title="Ajustes">
        {/* A settings list: each control under the name of what it changes. */}
        <div className="max-w-md divide-y overflow-hidden rounded-xl border bg-card">
          <AgentsSettingsLink />
          {/* The toggle renders nothing where push is unavailable: the section goes with it. */}
          <section aria-label="Notificações" className="space-y-1 p-4 [&:not(:has(>*+*))]:hidden">
            <h2 className="text-sm font-medium text-muted-foreground">Notificações</h2>
            <NotificationsToggle />
          </section>
          <section aria-label="Tema" className="flex min-h-14 items-center justify-between gap-2 px-4 py-2">
            <h2 className="text-base font-normal">Tema</h2>
            <ThemeToggle />
          </section>
          <section aria-label="Versão" className="space-y-1 p-4">
            <h2 className="text-sm font-medium text-muted-foreground">Versão</h2>
            <VersionStatus />
          </section>
        </div>
      </TabPage>
    </Suspense>
  )
}
