import { Suspense } from "react"

import { NotificationsToggle } from "@/components/cockpit/notifications-toggle"
import { TabPage } from "@/components/cockpit/tab-page"
import { VersionStatus } from "@/components/cockpit/version-status"
import { ThemeToggle } from "@/components/theme-toggle"

export default function SettingsPage() {
  return (
    <Suspense>
      <TabPage title="Ajustes">
        <div className="max-w-md space-y-4">
          <NotificationsToggle />
          <div className="flex items-start gap-2 pl-2">
            <VersionStatus />
            <div className="ml-auto">
              <ThemeToggle />
            </div>
          </div>
        </div>
      </TabPage>
    </Suspense>
  )
}
