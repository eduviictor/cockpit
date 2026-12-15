"use client"

import { useRouter } from "next/navigation"
import { type RefObject, useEffect } from "react"

// The home-screen app has no system back gesture: a drag to the right anywhere on the screen goes back, as in
// Instagram or Telegram. An edge-only strip is too thin to hit on a phone.
const SLOP_PX = 10
const SETTLE_MS = 200

export function useSwipeBack(ref: RefObject<HTMLElement | null>, href: string) {
  const router = useRouter()

  useEffect(() => {
    const el = ref.current
    if (!el) return
    const reduced = window.matchMedia("(prefers-reduced-motion: reduce)").matches
    let start: { x: number; y: number; at: number } | null = null
    let dragging = false
    let dx = 0

    const slide = (to: number) => {
      el.style.transition = reduced ? "" : `transform ${SETTLE_MS}ms ease-out`
      el.style.transform = to ? `translateX(${to}px)` : ""
    }
    const onStart = (event: TouchEvent) => {
      const touch = event.touches[0]
      const free = event.touches.length === 1 && !claimedSideways(event.target, el)
      start = free ? { x: touch.clientX, y: touch.clientY, at: event.timeStamp } : null
      dragging = false
      dx = 0
    }
    const onMove = (event: TouchEvent) => {
      if (!start) return
      const touch = event.touches[0]
      dx = touch.clientX - start.x
      const dy = touch.clientY - start.y
      if (!dragging) {
        // A vertical scroll stays a scroll, and so does a drag to the left.
        if ((Math.abs(dy) > SLOP_PX && Math.abs(dy) > dx) || dx < -SLOP_PX) start = null
        if (!start || dx < SLOP_PX) return
        dragging = true
        el.style.transition = ""
      }
      event.preventDefault()
      el.style.transform = `translateX(${Math.max(0, dx)}px)`
    }
    const onEnd = (event: TouchEvent) => {
      if (!start || !dragging) {
        start = null
        return
      }
      const flick = dx > 40 && dx / (event.timeStamp - start.at) > 0.5
      start = null
      if (dx < el.clientWidth * 0.35 && !flick) return slide(0)
      slide(el.clientWidth)
      setTimeout(() => router.push(href), reduced ? 0 : SETTLE_MS)
    }
    const onCancel = () => {
      start = null
      slide(0)
    }

    el.addEventListener("touchstart", onStart, { passive: true })
    el.addEventListener("touchmove", onMove, { passive: false })
    el.addEventListener("touchend", onEnd)
    el.addEventListener("touchcancel", onCancel)
    return () => {
      el.removeEventListener("touchstart", onStart)
      el.removeEventListener("touchmove", onMove)
      el.removeEventListener("touchend", onEnd)
      el.removeEventListener("touchcancel", onCancel)
    }
  }, [ref, href, router])
}

// Text boxes and anything that scrolls sideways (a long command, the attached images) keep the drag for themselves.
function claimedSideways(target: EventTarget | null, root: HTMLElement): boolean {
  for (let node = target instanceof Element ? target : null; node && node !== root; node = node.parentElement) {
    if (node.matches("textarea, input")) return true
    if (node.scrollWidth > node.clientWidth && getComputedStyle(node).overflowX !== "visible") return true
  }
  return false
}
