import { Suspense } from "react"

import { AgentScreen } from "@/components/cockpit/agents-screens"

export default function AgentOverviewRoute() {
  return (
    <Suspense>
      <AgentScreen section="" />
    </Suspense>
  )
}
