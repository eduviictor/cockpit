import { Suspense } from "react"

import { AgentsListScreen } from "@/components/cockpit/agents-screens"
import { TabPage } from "@/components/cockpit/tab-page"

export default function AgentsPage() {
  return (
    <Suspense>
      <TabPage title="Agentes">
        <AgentsListScreen />
      </TabPage>
    </Suspense>
  )
}
