import { Suspense } from "react"

import { AgentScreen } from "@/components/cockpit/agents-screens"

export default function AgentSettingsRoute() {
  return (
    <Suspense>
      <AgentScreen section="configuracoes" />
    </Suspense>
  )
}
