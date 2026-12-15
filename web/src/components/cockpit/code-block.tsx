"use client"

import { CheckIcon, CopyIcon } from "lucide-react"
import { type ReactNode, useRef, useState } from "react"
import { toast } from "sonner"

import { Button } from "@/components/ui/button"

export function CodeBlock({ children }: { children: ReactNode }) {
  const block = useRef<HTMLPreElement>(null)
  const [copied, setCopied] = useState(false)

  async function copy() {
    try {
      await navigator.clipboard.writeText(block.current?.textContent ?? "")
      setCopied(true)
      setTimeout(() => setCopied(false), 1500)
    } catch {
      toast.error("Não deu para copiar. Selecione o texto e copie à mão.")
    }
  }

  return (
    <div className="flex items-start rounded-md border bg-muted/40">
      <pre
        ref={block}
        className="min-w-0 flex-1 overflow-x-auto py-2 pl-3 font-mono text-xs [&_code]:bg-transparent [&_code]:p-0"
      >
        {children}
      </pre>
      <Button
        type="button"
        variant="ghost"
        size="icon"
        data-hit-area="own"
        aria-label={copied ? "Copiado" : "Copiar"}
        className="relative m-1 size-8 shrink-0 text-muted-foreground after:absolute after:-inset-1.5 after:content-['']"
        onClick={() => void copy()}
      >
        {copied ? <CheckIcon /> : <CopyIcon />}
      </Button>
    </div>
  )
}
