import { Suspense } from "react"

import { Cockpit } from "@/components/cockpit/cockpit"

export default function Home() {
  return (
    <Suspense>
      <Cockpit />
    </Suspense>
  )
}
