"use client"

import { cn } from "cn"
import { usePathname, useRouter } from "next/navigation"
import { useState } from "react"

import { SidebarInset, SidebarProvider } from "@/components/ui/sidebar"
import { useIsMobile } from "@/hooks/use-mobile"
import { useNow } from "@/hooks/use-sessions"
import type { Session } from "@/lib/api"

import { AppNav } from "./app-nav"
import { NewSessionDialog } from "./new-session-dialog"
import { SessionsSidebar } from "./sessions-sidebar"
import { needsAttention } from "./status"
import { TabBar } from "./tab-bar"

// Around every screen: on the PC the menu, plus the sessions column on the board and in a conversation;
// on the phone the tab bar (not inside a conversation).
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
  const pathname = usePathname()
  const mobile = useIsMobile()
  const inConversation = pathname.startsWith("/sessoes/")
  const onSessions = pathname === "/" || inConversation
  const [ownCreating, setOwnCreating] = useState(false)
  const isCreating = creating ?? ownCreating
  const setCreating = onCreatingChange ?? setOwnCreating
  const open = (id: string) => router.push(`/sessoes/${id}`)

  return (
    <SidebarProvider>
      {/* Not mounted on the phone, where the tab bar does the navigating: hidden copies would still be found. */}
      {!mobile && <AppNav onNew={() => setCreating(true)} />}
      {/* The sessions column only where the content is sessions: the board and a conversation. */}
      {!mobile && onSessions && (
        <SessionsSidebar sessions={sessions} now={now} activeId={activeId} onOpen={open} onChange={onChange} />
      )}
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
