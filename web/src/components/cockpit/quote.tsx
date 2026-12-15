"use client"

import { cn } from "cn"
import { QuoteIcon, XIcon } from "lucide-react"
import { type RefObject, useEffect, useState } from "react"

import { Button } from "@/components/ui/button"

const QUOTE_LINE = /^> ?/

/** A reply sent with a quote: the quoted lines, then a blank line, then what was written. */
export const withQuote = (quote: string | null, text: string) =>
  quote
    ? `${quote
        .split("\n")
        .map((line) => `> ${line}`)
        .join("\n")}\n\n${text}`
    : text

export function splitQuote(text: string): { quote: string | null; rest: string } {
  const lines = text.split("\n")
  const end = lines.findIndex((line) => !QUOTE_LINE.test(line))
  if (end <= 0 || lines[end] !== "") return { quote: null, rest: text }
  return {
    quote: lines
      .slice(0, end)
      .map((line) => line.replace(QUOTE_LINE, ""))
      .join("\n"),
    rest: lines.slice(end + 1).join("\n"),
  }
}

const LEAVE_AFTER_MS = 600

/** What is selected inside `within` right now; a selection anywhere else does not count. */
export function useSelectedText(within: RefObject<HTMLElement | null>) {
  const [selected, setSelected] = useState<string | null>(null)
  useEffect(() => {
    // The row takes room above the box, so it must not come or go mid double click: the text would
    // move under the mouse. It shows once the press ends and leaves only after a double click's pause.
    let pressed = false
    let leaving: ReturnType<typeof setTimeout> | undefined
    function follow() {
      if (pressed) return
      const selection = document.getSelection()
      const text = selection?.toString().trim()
      const area = within.current
      const inside = !!area && !!selection && area.contains(selection.anchorNode) && area.contains(selection.focusNode)
      clearTimeout(leaving)
      if (inside && text) setSelected(text)
      else leaving = setTimeout(() => setSelected(null), LEAVE_AFTER_MS)
    }
    const press = () => {
      pressed = true
    }
    const release = () => {
      pressed = false
      follow()
    }
    document.addEventListener("selectionchange", follow)
    document.addEventListener("pointerdown", press)
    document.addEventListener("pointerup", release)
    document.addEventListener("pointercancel", release)
    return () => {
      document.removeEventListener("selectionchange", follow)
      document.removeEventListener("pointerdown", press)
      document.removeEventListener("pointerup", release)
      document.removeEventListener("pointercancel", release)
      clearTimeout(leaving)
    }
  }, [within])
  return selected
}

// A fixed row by the box, not a floating button: on iOS a floater lands under the selection handles.
export function QuoteButton({ onQuote }: { onQuote: () => void }) {
  return (
    <Button
      type="button"
      variant="outline"
      size="sm"
      className="h-11 w-full justify-start gap-1.5 whitespace-nowrap md:h-8"
      // Pressing must not clear the selection before the click lands.
      onPointerDown={(event) => event.preventDefault()}
      onClick={onQuote}
    >
      <QuoteIcon aria-hidden className="size-4" />
      Citar trecho
    </Button>
  )
}

export function QuoteCard({ quote, onRemove }: { quote: string; onRemove: () => void }) {
  return (
    <div className="flex w-full items-start gap-2 rounded-md border-l-2 border-primary bg-muted py-1.5 pl-3">
      <p aria-label="Citação" className="line-clamp-3 flex-1 text-sm whitespace-pre-wrap text-muted-foreground">
        {quote}
      </p>
      <Button
        type="button"
        variant="ghost"
        size="icon"
        className="size-11 shrink-0 sm:size-8"
        aria-label="Remover citação"
        onClick={onRemove}
      >
        <XIcon />
      </Button>
    </div>
  )
}

export function QuotedText({ text, className }: { text: string; className?: string }) {
  const { quote, rest } = splitQuote(text)
  if (quote === null) return <>{text}</>
  return (
    <>
      <span className={cn("mb-1.5 line-clamp-3 border-l-2 border-primary-foreground/50 pl-2 opacity-80", className)}>
        {quote}
      </span>
      {rest}
    </>
  )
}
