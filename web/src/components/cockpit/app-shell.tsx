"use client"

import { cn } from "cn"
import { usePathname, useRouter } from "next/navigation"
import { useState } from "react"

import { SidebarInset, SidebarProvider } from "@/components/ui/sidebar"
import { useNow } from "@/hooks/use-sessions"
import type { Session } from "@/lib/api"

import { NewSessionDialog } from "./new-session-dialog"
import { SessionsSidebar } from "./sessions-sidebar"
import { needsAttention } from "./status"
import { TabBar } from "./tab-bar"

// Around every screen: the menu of sessions on the PC, the tab bar on the phone (not inside a conversation).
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
  const inConversation = usePathname().startsWith("/sessoes/")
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
        onChange={onChange}
        onNew={() => setCreating(true)}
      />
      <SidebarInset className={cn("min-w-0", !inConversation && "pb-24 md:pb-0")}>{children}</SidebarInset>
      {!inConversation && (
        <TabBar
          waiting={sessions.filter((s) => !s.archived && needsAttention(s)).length}
          onNew={() => setCreating(true)}
        />
      )}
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
