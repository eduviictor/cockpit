import { Suspense } from "react"

import { ConversationPage } from "@/components/cockpit/conversation"

export default function SessionPage() {
  return (
    <Suspense>
      <ConversationPage />
    </Suspense>
  )
}
