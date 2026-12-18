"use client"

import { useEffect, useState } from "react"

import { type Agent, api } from "@/lib/api"

// Agents run every few minutes; a minute is fresh enough for the menu dot.
const EVERY_MS = 60_000

// The menu and Ajustes only decorate with agents: a failure keeps the last list and shows nothing new.
export function useAgents() {
  const [agents, setAgents] = useState<Agent[]>([])
  useEffect(() => {
    let alive = true
    const load = () =>
      api.agents().then(
        (next) => alive && setAgents(next),
        () => undefined,
      )
    load()
    const timer = setInterval(load, EVERY_MS)
    return () => {
      alive = false
      clearInterval(timer)
    }
  }, [])
  return agents
}
