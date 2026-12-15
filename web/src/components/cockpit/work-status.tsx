"use client"

import { cn } from "cn"
import { CodeIcon, ExternalLinkIcon } from "lucide-react"
import { useEffect, useState } from "react"

import { Button } from "@/components/ui/button"

import { api, type Changes, type Session } from "@/lib/api"

import { ChecksText } from "./changes-sheet"

export const MERGE_GO_AHEAD = "Merge liberado: pode fazer e ir mergeando o que ficar pronto, com o CI verde."

// Something left to merge: changed files, or an open PR. A merged or closed one is done.
export function hasWorkToMerge(changes: Changes): boolean {
  const pr = changes.pr
  return pr?.state === "OPEN" || (changes.files.length > 0 && pr?.state !== "MERGED")
}

// Where the work stands, read-only; refreshed on open and whenever a turn ends.
export function WorkStatus({ session }: { session: Session }) {
  const [changes, setChanges] = useState<Changes | null>(null)
  useEffect(() => {
    if (session.status === "running") return
    let live = true
    api.changes(session.id).then(
      (next) => live && setChanges(next),
      () => live && setChanges(null),
    )
    return () => {
      live = false
    }
  }, [session.id, session.status])

  if (!changes?.repo || (changes.files.length === 0 && !changes.pr)) return null
  const pr = changes.pr
  const open = pr?.state === "OPEN"
  return (
    <>
      <p
        aria-label="Andamento"
        className="flex w-full min-w-0 basis-full items-center gap-3 text-xs text-muted-foreground"
      >
        {changes.files.length > 0 && (
          <span className="shrink-0 tabular-nums">
            {changes.files.length} {changes.files.length === 1 ? "arquivo" : "arquivos"}
          </span>
        )}
        {pr && <span className="shrink-0 font-medium text-foreground">PR #{pr.number}</span>}
        {pr && !open && <span className="shrink-0">{pr.state === "MERGED" ? "mergeado" : "fechado"}</span>}
        {open && pr.checks && <ChecksText checks={pr.checks} className="shrink-0" />}
        {changes.branch && (
          // On the phone the open-PR button needs the room; the PR number already says which work.
          <span className={cn("min-w-0 truncate font-mono", pr?.state === "OPEN" && "max-sm:hidden")}>
            {changes.branch}
          </span>
        )}
        <OpenWork session={session} changes={changes} />
      </p>
    </>
  )
}

const openWork = "relative ml-auto h-8 shrink-0 whitespace-nowrap after:absolute after:inset-x-0 after:-inset-y-1.5"

// One way into the work: the open PR anywhere; without one, the folder in VS Code, on the PC only.
function OpenWork({ session, changes }: { session: Session; changes: Changes }) {
  if (changes.pr?.state === "OPEN")
    return (
      <Button asChild variant="outline" size="sm" className={openWork}>
        <a href={changes.pr.url} target="_blank" rel="noreferrer">
          <ExternalLinkIcon aria-hidden className="size-3.5" />
          Abrir PR
        </a>
      </Button>
    )
  if (changes.files.length === 0) return null
  return (
    // A phone has no VS Code to open, and the folder lives on the PC.
    <Button asChild variant="outline" size="sm" className={`${openWork} [@media(pointer:coarse)]:hidden`}>
      <a href={`vscode://file${session.cwd}`}>
        <CodeIcon aria-hidden className="size-3.5" />
        Abrir no VS Code
      </a>
    </Button>
  )
}
