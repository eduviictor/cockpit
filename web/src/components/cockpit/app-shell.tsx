"use client"

import { useRouter } from "next/navigation"
import { useState } from "react"

import { SidebarInset, SidebarProvider } from "@/components/ui/sidebar"
import { useNow } from "@/hooks/use-sessions"
import type { Session } from "@/lib/api"

import { NewSessionDialog } from "./new-session-dialog"
import { SessionsSidebar } from "./sessions-sidebar"

// The menu of sessions around every screen: fixed on the PC, a drawer on the phone.
export function AppShell({
  sessions,
  activeId,
  onChange,
  creating,
  onCreatingChange,
  children,
}: {
  sessions: Session[]
  activeId?: string
  onChange: (session: Session) => void
  creating?: boolean
  onCreatingChange?: (open: boolean) => void
  children: React.ReactNode
}) {
  const now = useNow()
  const router = useRouter()
  const [ownCreating, setOwnCreating] = useState(false)
  const isCreating = creating ?? ownCreating
  const setCreating = onCreatingChange ?? setOwnCreating
  const open = (id: string) => router.push(`/sessoes/${id}`)

  return (
    <SidebarProvider>
      <SessionsSidebar
        sessions={sessions}
        now={now}
        activeId={activeId}
        onOpen={open}
        onNew={() => setCreating(true)}
      />
      <SidebarInset className="min-w-0">{children}</SidebarInset>
      <NewSessionDialog
        sessions={sessions}
        open={isCreating}
        onOpenChange={setCreating}
        onCreated={(session) => {
          onChange(session)
          setCreating(false)
          open(session.id)
        }}
      />
    </SidebarProvider>
  )
}
