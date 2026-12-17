"use client"

import { useCallback, useEffect, useState } from "react"

import { api, type ChatEntry, type Session, type SessionEvent, type TextEvent } from "@/lib/api"

type State = { status: "loading" } | { status: "error" } | { status: "ready"; sessions: Session[] }

type EntryListener = (sessionId: string, entry: ChatEntry) => void
const entryListeners = new Set<EntryListener>()

export function onEntry(listener: EntryListener) {
  entryListeners.add(listener)
  return () => {
    entryListeners.delete(listener)
  }
}

// The message each session is writing now; the finished one arrives as an entry and replaces it.
const writing = new Map<string, string>()
const textListeners = new Set<(sessionId: string, text: string) => void>()

function setWriting(sessionId: string, text: string) {
  if ((writing.get(sessionId) ?? "") === text) return
  if (text) writing.set(sessionId, text)
  else writing.delete(sessionId)
  for (const listener of textListeners) listener(sessionId, text)
}

// State, not an external store: it must commit together with the entry that replaces the text.
export function useWriting(sessionId: string) {
  const [text, setText] = useState(() => writing.get(sessionId) ?? "")
  useEffect(() => {
    const listener = (id: string, next: string) => {
      if (id === sessionId) setText(next)
    }
    textListeners.add(listener)
    return () => {
      textListeners.delete(listener)
    }
  }, [sessionId])
  return text
}

// Fired when the live stream comes back after a gap: whoever shows data loads it again.
const resyncListeners = new Set<() => void>()

export function onResync(listener: () => void) {
  resyncListeners.add(listener)
  return () => {
    resyncListeners.delete(listener)
  }
}

function upsert(sessions: Session[], session: Session) {
  // A POST response can land after a newer SSE update for the same session.
  const current = sessions.find((s) => s.id === session.id)
  if (current && current.updated_at > session.updated_at) return sessions
  const rest = sessions.filter((s) => s.id !== session.id)
  return [session, ...rest].sort((a, b) => b.updated_at.localeCompare(a.updated_at))
}

// Two missed pings (the API sends one every 15 s) and a margin.
const STALE_STREAM_MS = 40_000

export function useSessions() {
  const [state, setState] = useState<State>({ status: "loading" })

  const fetchSessions = useCallback(() => {
    api
      .sessions()
      .then((sessions) => setState({ status: "ready", sessions }))
      .catch(() => setState({ status: "error" }))
  }, [])

  const reload = useCallback(() => {
    setState({ status: "loading" })
    fetchSessions()
  }, [fetchSessions])

  const apply = useCallback((session: Session) => {
    setState((current) =>
      current.status === "ready" ? { status: "ready", sessions: upsert(current.sessions, session) } : current,
    )
  }, [])

  const drop = useCallback((id: string) => {
    setState((current) =>
      current.status === "ready" ? { status: "ready", sessions: current.sessions.filter((s) => s.id !== id) } : current,
    )
  }, [])

  useEffect(() => {
    fetchSessions()
    let events: EventSource | undefined
    let connected = false
    let retry: ReturnType<typeof setTimeout> | undefined
    let heardAt = Date.now()
    const heard = () => (heardAt = Date.now())
    const connect = () => {
      clearTimeout(retry)
      events?.close()
      heard()
      events = new EventSource("/api/events")
      events.addEventListener("ping", heard)
      events.addEventListener("text", (message: MessageEvent<string>) => {
        heard()
        const { session_id, text, start } = JSON.parse(message.data) as TextEvent
        setWriting(session_id, start ? text : (writing.get(session_id) ?? "") + text)
      })
      // After a gap (deploy, phone asleep) reload what changed meanwhile.
      events.onopen = () => {
        heard()
        // What is still being written comes again whole, right after this.
        for (const sessionId of [...writing.keys()]) setWriting(sessionId, "")
        if (connected) {
          fetchSessions()
          for (const listener of resyncListeners) listener()
        }
        connected = true
      }
      events.onmessage = (message: MessageEvent<string>) => {
        heard()
        const event = JSON.parse(message.data) as SessionEvent
        if (event.removed) {
          drop(event.session.id)
          return
        }
        apply(event.session)
        if (event.entry?.kind === "assistant" || event.session.status !== "running") setWriting(event.session.id, "")
        if (event.entry) for (const listener of entryListeners) listener(event.session.id, event.entry)
      }
      // The browser gives up for good after an error response (the API redeploying): retry by hand.
      events.onerror = () => {
        if (events?.readyState === EventSource.CLOSED) retry = setTimeout(connect, 3000)
      }
    }
    // iOS drops the stream silently while the app is in the background.
    const onVisible = () => {
      if (document.visibilityState === "visible") connect()
    }
    // iOS can also kill the connection while the page stays open, with no error: the API pings every 15 s.
    const watchdog = setInterval(() => {
      if (Date.now() - heardAt > STALE_STREAM_MS) connect()
    }, 5000)
    connect()
    document.addEventListener("visibilitychange", onVisible)
    return () => {
      clearInterval(watchdog)
      clearTimeout(retry)
      events?.close()
      document.removeEventListener("visibilitychange", onVisible)
    }
  }, [fetchSessions, apply, drop])

  return { state, reload, apply }
}

export function useNow(intervalMs = 30_000) {
  const [now, setNow] = useState(() => Date.now())
  useEffect(() => {
    const timer = setInterval(() => setNow(Date.now()), intervalMs)
    return () => clearInterval(timer)
  }, [intervalMs])
  return now
}
