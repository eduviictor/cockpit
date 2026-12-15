"use client"

import { useEffect } from "react"

// iOS ignores user-scalable=no; only cancelling its gesture events stops the pinch.
export function NoPinchZoom() {
  useEffect(() => {
    const stop = (event: Event) => event.preventDefault()
    document.addEventListener("gesturestart", stop)
    return () => document.removeEventListener("gesturestart", stop)
  }, [])
  return null
}
