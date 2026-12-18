import { Suspense } from "react"

import { AgentScreen } from "@/components/cockpit/agents-screens"

export default function AgentRulesRoute() {
  return (
    <Suspense>
      <AgentScreen section="regras" />
    </Suspense>
  )
}
