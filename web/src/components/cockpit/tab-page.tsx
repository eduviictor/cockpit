"use client"

import { useSessions } from "@/hooks/use-sessions"

import { AppShell } from "./app-shell"

export function TabScreen({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <div className="mx-auto w-full max-w-6xl flex-1 space-y-6 px-4 py-8 sm:px-8">
      <h1 className="text-2xl font-semibold max-md:text-[34px] max-md:leading-tight sm:text-3xl">{title}</h1>
      {children}
    </div>
  )
}

export function TabPage({ title, children }: { title: string; children: React.ReactNode }) {
  const { state, apply } = useSessions()
  return (
    <AppShell sessions={state.status === "ready" ? state.sessions : []} onChange={apply}>
      <TabScreen title={title}>{children}</TabScreen>
    </AppShell>
  )
}
