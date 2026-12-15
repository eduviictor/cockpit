"use client"

import { cn } from "cn"
import { useRef, useState } from "react"

const REVEAL = 150

export function SwipeRow({
  children,
  actions,
  onOpen,
  label,
}: {
  children: React.ReactNode
  actions: React.ReactNode
  onOpen: () => void
  label: string
}) {
  const [offset, setOffset] = useState(0)
  const [dragging, setDragging] = useState(false)
  const start = useRef<{ x: number; from: number } | null>(null)
  const moved = useRef(false)
  const opened = offset < 0

  return (
    <div className="relative overflow-hidden border-t">
      <div
        aria-hidden={!opened}
        inert={!opened}
        className="absolute inset-y-0 right-0 flex"
        style={{ width: REVEAL }}
        onClick={() => setOffset(0)}
      >
        {actions}
      </div>
      <div
        role="button"
        tabIndex={0}
        aria-label={label}
        onKeyDown={(event) => {
          if (event.key !== "Enter" && event.key !== " ") return
          event.preventDefault()
          onOpen()
        }}
        onPointerDown={(event) => {
          start.current = { x: event.clientX, from: offset }
          moved.current = false
          setDragging(true)
        }}
        onPointerMove={(event) => {
          if (!start.current) return
          const dx = event.clientX - start.current.x
          if (Math.abs(dx) > 6) moved.current = true
          if (moved.current) setOffset(Math.min(0, Math.max(-REVEAL, start.current.from + dx)))
        }}
        onPointerUp={() => {
          start.current = null
          setDragging(false)
          if (!moved.current) return opened ? setOffset(0) : onOpen()
          setOffset((value) => (value < -REVEAL / 2 ? -REVEAL : 0))
        }}
        onPointerCancel={() => {
          start.current = null
          setDragging(false)
          setOffset(0)
        }}
        className={cn(
          "relative touch-pan-y bg-background select-none",
          !dragging && "transition-transform motion-reduce:transition-none",
        )}
        style={{ transform: `translateX(${offset}px)` }}
      >
        {children}
      </div>
    </div>
  )
}
