import { Suspense } from "react"

import { AgentScreen } from "@/components/cockpit/agents-screens"

export default function AgentAlertsRoute() {
  return (
    <Suspense>
      <AgentScreen section="avisos" />
    </Suspense>
  )
}
