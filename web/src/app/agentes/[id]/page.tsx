import { Suspense } from "react"

import { AgentScreen } from "@/components/cockpit/agents-screens"

export default function AgentRoute() {
  return (
    <Suspense>
      <AgentScreen />
    </Suspense>
  )
}
