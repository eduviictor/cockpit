import { Suspense } from "react"

import { SessionsPage } from "@/components/cockpit/sessions-list"

export default function Sessions() {
  return (
    <Suspense>
      <SessionsPage />
    </Suspense>
  )
}
