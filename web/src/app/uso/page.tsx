import { Suspense } from "react"

import { PlanUsageStrip } from "@/components/cockpit/plan-usage"
import { TabPage } from "@/components/cockpit/tab-page"

export default function UsagePage() {
  return (
    <Suspense>
      <TabPage title="Uso">
        <PlanUsageStrip page />
      </TabPage>
    </Suspense>
  )
}
