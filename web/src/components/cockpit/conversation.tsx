"use client"

import { cn } from "cn"
import {
  ChevronLeftIcon,
  BotIcon,
  ChevronRightIcon,
  ClockIcon,
  FileTextIcon,
  GlobeIcon,
  ListIcon,
  type LucideIcon,
  PaperclipIcon,
  PlusIcon,
  PencilIcon,
  SearchIcon,
  TerminalIcon,
  PauseIcon,
  PlayIcon,
  SendIcon,
  SquareIcon,
  WrenchIcon,
  ZapIcon,
} from "lucide-react"
import Link from "next/link"
import { useParams } from "next/navigation"
import { memo, useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from "react"
import { toast } from "sonner"

import { Button } from "@/components/ui/button"
import { Skeleton } from "@/components/ui/skeleton"
import { Textarea } from "@/components/ui/textarea"
import { EmptyState, ErrorState } from "@/components/app/states"
import { onEntry, onResync, useNow, useSessions, useWriting } from "@/hooks/use-sessions"
import { useIsMobile } from "@/hooks/use-mobile"
import { useSwipeBack } from "@/hooks/use-swipe-back"
import { formatElapsed } from "@/lib/format"
import {
  api,
  ApiError,
  type Attachment,
  type ChatEntry,
  folderName,
  PLAN_TOOL,
  type QueuedMessage,
  type Session,
} from "@/lib/api"

import { AttachmentList, FileChips, MAX_ATTACHMENTS, readAttachments, withAttachments } from "./attachments"
import { ArtifactButton, artifactPath } from "./artifact-sheet"
import { AppShell } from "./app-shell"
import { Markdown } from "./markdown"
import { PermissionActions } from "./permission-actions"
import { QuoteButton, QuoteCard, QuotedText, splitQuote, useSelectedText, withQuote } from "./quote"
import { BackgroundTasks } from "./background-tasks"
import { CommandRun, commandOf } from "./command-run"
import { Thumbnails } from "./thumbnails"
import { WorkStatus } from "./work-status"
import { Questions } from "./questions"
import { SessionMenu } from "./session-menu"
import { modes, SessionSettings } from "./session-settings"
import { commandQuery, matchCommands, SlashCommands } from "./slash-commands"
import {
  AccountTag,
  contextFull,
  ContextTag,
  ContextWarning,
  liveHint,
  StatusMark,
  statusLabel,
  TerminalTag,
  TurnStatus,
} from "./status"

const toolIcons: Record<string, LucideIcon> = {
  Read: FileTextIcon,
  Edit: PencilIcon,
  MultiEdit: PencilIcon,
  Write: PencilIcon,
  NotebookEdit: PencilIcon,
  Grep: SearchIcon,
  Glob: SearchIcon,
  Bash: TerminalIcon,
  WebFetch: GlobeIcon,
  WebSearch: GlobeIcon,
  Task: BotIcon,
  Agent: BotIcon,
}

// Ticks while a tool runs: a long command shows it is alive, and since when.
function Running({ since }: { since: string }) {
  const now = useNow(1000)
  return (
    <span className="shrink-0 text-xs text-muted-foreground tabular-nums">
      <span className="sr-only">Rodando há </span>
      {formatElapsed(since, now)}
    </span>
  )
}

// Tools of this turn still without a result.
function runningTools(entries: ChatEntry[]): Set<ChatEntry> {
  const turn = entries.slice(entries.findLastIndex((e) => e.kind === "user") + 1)
  const done = new Set(turn.flatMap((e) => (e.kind === "tool_result" && e.tool_use_id ? [e.tool_use_id] : [])))
  return new Set(
    turn.filter(
      (e, i) =>
        e.kind === "tool_use" && (e.tool_use_id ? !done.has(e.tool_use_id) : turn[i + 1]?.kind !== "tool_result"),
    ),
  )
}

// A running command comes again as its output grows: update it in place.
function withEntry(entries: ChatEntry[], entry: ChatEntry): ChatEntry[] {
  const runId = entry.run?.id
  const at = runId ? entries.findIndex((e) => e.run?.id === runId) : -1
  return at < 0 ? [...entries, entry] : entries.map((e, i) => (i === at ? entry : e))
}

const sameEntry = (a: ChatEntry, b: ChatEntry) =>
  !a.run && a.at === b.at && a.kind === b.kind && a.text === b.text && a.tool_use_id === b.tool_use_id

function ToolRow({ entry, result, running }: { entry: ChatEntry; result?: ChatEntry; running: boolean }) {
  const [open, setOpen] = useState(false)
  const detail = entry.detail && entry.detail !== entry.text ? entry.detail : null
  const expandable = Boolean(detail || result)
  const Icon = toolIcons[entry.tool ?? ""] ?? WrenchIcon
  const artifact = artifactPath(entry.tool, entry.detail)
  return (
    <div className="rounded-md border bg-muted/40 text-sm">
      <div className="flex items-center gap-1 pr-1">
        <button
          type="button"
          onClick={() => setOpen((v) => !v)}
          aria-expanded={expandable ? open : undefined}
          className="flex min-h-11 w-full items-center gap-2 px-2.5 py-2 text-left sm:min-h-0"
        >
          <Icon aria-hidden className="size-3.5 shrink-0 text-muted-foreground" />
          <span className="min-w-0 flex-1 truncate">{entry.text}</span>
          {running && <Running since={entry.at} />}
          {expandable && <ChevronRightIcon className={cn("size-3.5 transition-transform", open && "rotate-90")} />}
        </button>
        {artifact && <ArtifactButton path={artifact} />}
      </div>
      {/* What a tool read (a screenshot) shows even folded: it is the evidence. */}
      <Thumbnails images={result?.images ?? []} className="px-2.5 pb-2" />
      {open && detail && (
        // A command must not break inside a flag: it scrolls sideways within its own box.
        <code className="block overflow-x-auto border-t px-2.5 py-2 font-mono text-xs whitespace-pre">{detail}</code>
      )}
      {open && result && (
        <pre className="max-h-64 overflow-auto border-t px-2.5 py-2 font-mono text-xs whitespace-pre-wrap text-muted-foreground">
          {result.text || "(sem saída)"}
        </pre>
      )}
    </div>
  )
}

// The summary the CLI writes when the context fills up: one quiet line, read on demand.
function Summary({ entry }: { entry: ChatEntry }) {
  const [open, setOpen] = useState(false)
  return (
    <div className="text-sm text-muted-foreground">
      <button
        type="button"
        onClick={() => setOpen((v) => !v)}
        aria-expanded={open}
        className="flex min-h-11 items-center gap-1.5 text-left sm:min-h-0"
      >
        <span>{entry.text}</span>
        <ChevronRightIcon aria-hidden className={cn("size-3.5 shrink-0 transition-transform", open && "rotate-90")} />
      </button>
      {open && (
        <div className="mt-1 max-h-96 max-w-prose overflow-y-auto rounded-md border bg-muted/40 px-3 py-2 text-foreground">
          <Markdown text={entry.detail ?? ""} />
        </div>
      )}
    </div>
  )
}

type Tool = { key: number; entry: ChatEntry; result?: ChatEntry }
type Row =
  | { kind: "tools"; tools: Tool[] }
  | { kind: "text"; key: number; entry: ChatEntry }
  | { kind: "plan"; key: number; entry: ChatEntry }

// From this many actions in a row, they fold into one line: long sessions bury the text otherwise.
const GROUP_FROM = 3

function toRows(entries: ChatEntry[]): Row[] {
  const rows: Row[] = []
  const results = new Map(
    entries.flatMap((e) => (e.kind === "tool_result" && e.tool_use_id ? [[e.tool_use_id, e]] : [])),
  )
  entries.forEach((entry, index) => {
    if (entry.kind === "tool_result") return
    if (entry.kind !== "tool_use") {
      rows.push({ kind: "text", key: index, entry })
      return
    }
    // A plan is read in full, like a message, never folded among actions.
    if (entry.tool === PLAN_TOOL && entry.detail && entry.detail !== entry.tool) {
      rows.push({ kind: "plan", key: index, entry })
      return
    }
    const next = entries[index + 1]
    const result = entry.tool_use_id ? results.get(entry.tool_use_id) : next?.kind === "tool_result" ? next : undefined
    const tool = { key: index, entry, result }
    const last = rows.at(-1)
    if (last?.kind === "tools") last.tools.push(tool)
    else rows.push({ kind: "tools", tools: [tool] })
  })
  return rows
}

function ToolGroup({ tools, running }: { tools: Tool[]; running: Set<ChatEntry> }) {
  const [open, setOpen] = useState(false)
  const active = tools.findLast((tool) => running.has(tool.entry))?.entry
  const latest = active ?? tools[tools.length - 1].entry
  return (
    <div className="flex flex-col gap-2">
      <button
        type="button"
        onClick={() => setOpen((v) => !v)}
        aria-expanded={open}
        className="flex min-h-11 w-full items-center gap-2 rounded-md border bg-muted/40 px-2.5 py-2 text-left text-sm sm:min-h-0"
      >
        <ListIcon aria-hidden className="size-3.5 shrink-0 text-muted-foreground" />
        <span className="shrink-0 font-medium tabular-nums">{tools.length} ações</span>
        <span className="min-w-0 flex-1 truncate text-muted-foreground">{latest.text}</span>
        {active && <Running since={active.at} />}
        <ChevronRightIcon className={cn("size-3.5 shrink-0 transition-transform", open && "rotate-90")} />
      </button>
      {!open && <Thumbnails images={tools.flatMap((tool) => tool.result?.images ?? [])} />}
      {/* A page the session wrote is a result too: it stays reachable with the group folded. */}
      {!open &&
        [...new Set(tools.map((tool) => artifactPath(tool.entry.tool, tool.entry.detail)))].map(
          (path) =>
            path && (
              <div key={path} className="flex items-center gap-2 text-sm text-muted-foreground">
                <span className="min-w-0 flex-1 truncate">{path.split("/").pop()}</span>
                <ArtifactButton path={path} />
              </div>
            ),
        )}
      {open && (
        <div className="flex flex-col gap-2 border-l pl-3">
          {tools.map((tool) => (
            <ToolRow key={tool.key} entry={tool.entry} result={tool.result} running={running.has(tool.entry)} />
          ))}
        </div>
      )}
    </div>
  )
}

// The message as it is written. Its own component: each piece redraws only this.
function Writing({ sessionId, onGrow }: { sessionId: string; onGrow: () => void }) {
  const text = useWriting(sessionId)
  useLayoutEffect(onGrow, [text, onGrow])
  if (!text.trim()) return null
  return (
    <div className="max-w-prose">
      <Markdown text={text} />
    </div>
  )
}

// Memoized: typing in the box must not redraw the conversation.
const Entries = memo(function Entries({
  entries,
  running,
  onStop,
}: {
  entries: ChatEntry[]
  running: Set<ChatEntry>
  onStop?: (runId: string) => void
}) {
  return (
    <>
      {toRows(entries).map((row) => {
        if (row.kind === "tools")
          return row.tools.length >= GROUP_FROM ? (
            <ToolGroup key={row.tools[0].key} tools={row.tools} running={running} />
          ) : (
            row.tools.map((tool) => (
              <ToolRow key={tool.key} entry={tool.entry} result={tool.result} running={running.has(tool.entry)} />
            ))
          )
        if (row.kind === "plan")
          return (
            <section key={row.key} aria-label="Plano" className="rounded-lg border bg-card px-3 py-2.5">
              <h2 className="mb-1.5 text-sm font-semibold">Plano</h2>
              <Markdown text={row.entry.detail ?? ""} />
            </section>
          )
        if (row.entry.kind === "command") {
          const run = row.entry.run
          return (
            <CommandRun
              key={row.key}
              entry={row.entry}
              onStop={run?.running && onStop ? () => onStop(run.id) : undefined}
            />
          )
        }
        if (row.entry.kind === "notice" && row.entry.detail) return <Summary key={row.key} entry={row.entry} />
        if (row.entry.kind === "assistant")
          return (
            <div key={row.key} className="max-w-prose">
              <Markdown text={row.entry.text} />
            </div>
          )
        if (row.entry.kind === "user" && (row.entry.images?.length || row.entry.files?.length))
          return (
            <div key={row.key} className="flex max-w-prose flex-col items-end gap-1.5 self-end">
              <Thumbnails images={row.entry.images ?? []} className="justify-end" />
              <FileChips files={row.entry.files ?? []} className="justify-end" />
              {row.entry.text && (
                <p className="rounded-lg bg-primary px-3 py-2 text-sm whitespace-pre-wrap text-primary-foreground">
                  <QuotedText text={row.entry.text} />
                </p>
              )}
            </div>
          )
        return (
          <p
            key={row.key}
            className={cn(
              "max-w-prose text-sm whitespace-pre-wrap",
              row.entry.kind === "user" && "self-end rounded-lg bg-primary px-3 py-2 text-primary-foreground",
              row.entry.kind === "notice" && "text-muted-foreground",
            )}
          >
            <QuotedText text={row.entry.text} />
          </p>
        )
      })}
    </>
  )
})

// Sent while the turn runs; each one moves into the conversation when the CLI picks it up.
// Quiet lines in the column of your own messages; a tap opens one with what can be done to it.
function Queue({
  queue,
  onReadNow,
  onCancel,
  onEdit,
}: {
  queue: QueuedMessage[]
  onReadNow?: () => Promise<void>
  onCancel?: (messageId: string) => Promise<void>
  onEdit?: (message: QueuedMessage) => Promise<void>
}) {
  const [open, setOpen] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  async function act(run: () => Promise<void>) {
    setBusy(true)
    try {
      await run()
      setOpen(null)
    } finally {
      setBusy(false)
    }
  }
  const action = "h-8 px-2 text-muted-foreground max-md:h-11"
  return (
    <section aria-label="Na fila" className="mt-1 flex flex-col items-end">
      {queue.map((message) => {
        const opened = open === message.id
        return (
          <div key={message.id} className="flex w-full max-w-prose flex-col items-end">
            <button
              type="button"
              disabled={!onCancel}
              aria-expanded={opened}
              onClick={() => setOpen(opened ? null : message.id)}
              className={cn(
                "min-h-8 max-w-full rounded-md px-3 py-1 text-right text-sm text-muted-foreground focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none enabled:hover:text-foreground",
                opened ? "whitespace-pre-wrap text-foreground" : "truncate",
              )}
            >
              {opened ? (
                <QuotedText text={message.text} className="border-foreground/30" />
              ) : (
                splitQuote(message.text).rest
              )}
            </button>
            {opened && (
              <div className="flex">
                {onEdit && (
                  <Button
                    variant="ghost"
                    size="sm"
                    className={action}
                    disabled={busy}
                    onClick={() => void act(() => onEdit(message))}
                  >
                    Editar
                  </Button>
                )}
                {onCancel && (
                  <Button
                    variant="ghost"
                    size="sm"
                    className={action}
                    aria-label="Tirar da fila"
                    disabled={busy}
                    onClick={() => void act(() => onCancel(message.id))}
                  >
                    Tirar
                  </Button>
                )}
                {onReadNow && (
                  <Button
                    variant="ghost"
                    size="sm"
                    className={cn(action, "text-foreground")}
                    title="Para o que está rodando e entrega a fila (Ctrl+Enter com a caixa vazia)"
                    disabled={busy}
                    onClick={() => void act(onReadNow)}
                  >
                    Enviar agora
                  </Button>
                )}
              </div>
            )}
          </div>
        )
      })}
      <p className="flex items-center gap-1 px-3 pt-0.5 text-xs text-muted-foreground/70">
        <ClockIcon aria-hidden className="size-3" />
        Na fila
      </p>
    </section>
  )
}

// On a wide screen the bars run edge to edge while their content keeps a readable 48rem column.
// On the phone the request floats above the box instead of replacing it.
const floating =
  "max-md:absolute max-md:inset-x-2.5 max-md:bottom-full max-md:mb-2 max-md:overflow-hidden max-md:rounded-2xl max-md:border max-md:bg-card max-md:shadow-lg"
const column = "md:px-[max(1rem,calc((100%-48rem)/2))]"

const isTouch = () => window.matchMedia("(pointer: coarse)").matches

export function ConversationPage() {
  const { id } = useParams<{ id: string }>()
  const { state, reload, apply } = useSessions()
  return (
    <AppShell sessions={state.status === "ready" ? state.sessions : []} activeId={id} onChange={apply}>
      <ConversationScreen id={id} state={state} reload={reload} apply={apply} />
    </AppShell>
  )
}

function ConversationScreen({
  id,
  state,
  reload,
  apply,
}: { id: string; apply: (session: Session) => void } & Pick<ReturnType<typeof useSessions>, "state" | "reload">) {
  if (state.status === "error")
    return (
      <Frame>
        <ErrorState
          title="Não deu para falar com o cockpit"
          description="O servidor local não respondeu. Confira se o serviço está ligado."
          onRetry={reload}
        />
      </Frame>
    )
  if (state.status === "loading")
    return (
      <Frame>
        <ConversationSkeleton />
      </Frame>
    )
  const session = state.sessions.find((s) => s.id === id)
  if (!session)
    return (
      <Frame>
        <EmptyState
          icon={WrenchIcon}
          title="Sessão não encontrada"
          description="Ela pode ter saído da lista do terminal."
          action={
            <Button variant="outline" asChild>
              <Link href="/">Voltar ao painel</Link>
            </Button>
          }
        />
      </Frame>
    )
  // Keyed: switching sessions from the menu starts fresh, with that session's own draft.
  return <Conversation key={session.id} session={session} onChange={apply} />
}

function Frame({ children }: { children: React.ReactNode }) {
  return (
    <div className="mx-auto flex h-dvh w-full max-w-3xl flex-col px-4 pt-[env(safe-area-inset-top)]">
      <div className="flex h-14 items-center">
        <BackLink />
      </div>
      <div className="flex flex-1 flex-col justify-center">{children}</div>
    </div>
  )
}

function BackLink() {
  return (
    // On the PC the menu is always there; the arrow is for the phone.
    <Button variant="ghost" className="h-11 shrink-0 gap-0 pr-3 pl-1 text-primary md:hidden" asChild>
      <Link href="/" aria-label="Voltar ao painel">
        <ChevronLeftIcon className="size-6" />
        Painel
      </Link>
    </Button>
  )
}

function ConversationSkeleton() {
  return (
    <div className="flex flex-col gap-3">
      <Skeleton className="h-10 w-2/3 self-end" />
      <Skeleton className="h-16 w-4/5" />
      <Skeleton className="h-8 w-3/5" />
    </div>
  )
}

function Conversation({ session, onChange }: { session: Session; onChange: (session: Session) => void }) {
  const [entries, setEntries] = useState<ChatEntry[] | null>(null)
  const [more, setMore] = useState(false)
  // Kept on the device: a reload, or iOS closing the app in the background, must not lose a draft.
  const draftKey = `cockpit:draft:${session.id}`
  const [text, setTextState] = useState(() => localStorage.getItem(draftKey) ?? "")
  const setText = (value: string) => {
    setTextState(value)
    if (value) localStorage.setItem(draftKey, value)
    else localStorage.removeItem(draftKey)
  }
  const [attachments, setAttachments] = useState<Attachment[]>([])
  const [dropping, setDropping] = useState(false)
  const [quote, setQuote] = useState<string | null>(null)
  const picker = useRef<HTMLInputElement>(null)
  const [sending, setSending] = useState(false)
  // After "Pedir mudanças" the box opens focused, asking what to change.
  const [revising, setRevising] = useState(false)
  const [toggling, setToggling] = useState(false)
  const list = useRef<HTMLDivElement>(null)
  const screen = useRef<HTMLDivElement>(null)
  useSwipeBack(screen, "/")
  // Follow new messages only while the reader is at the end of the list.
  const stick = useRef(true)
  const lastTop = useRef(0)
  const sessionId = session.id
  // A terminal session is written by another process: reload when discovery sees it change.
  const terminalStamp = session.origin === "terminal" ? session.updated_at : null
  const [resyncs, setResyncs] = useState(0)
  const mobile = useIsMobile()

  useEffect(() => onResync(() => setResyncs((n) => n + 1)), [])

  useEffect(() => {
    let alive = true
    // What arrives while the list loads: a big one takes seconds on the phone, and must not drop it.
    let meanwhile: ChatEntry[] | null = []
    api
      .conversation(sessionId)
      .then((loaded) => {
        if (!alive) return
        const missed = (meanwhile ?? []).filter((entry) => !loaded.some((e) => sameEntry(e, entry)))
        meanwhile = null
        setEntries(missed.reduce(withEntry, loaded))
      })
      .catch(() => {
        if (!alive) return
        const arrived = meanwhile ?? []
        meanwhile = null
        setEntries((current) => current ?? arrived)
      })
    const stop = onEntry((id, entry) => {
      if (id !== sessionId) return
      meanwhile?.push(entry)
      setEntries((current) => current && withEntry(current, entry))
    })
    return () => {
      alive = false
      stop()
    }
  }, [sessionId, terminalStamp, resyncs])

  const selected = useSelectedText(list)
  function quoteSelected() {
    if (!selected) return
    setQuote(selected)
    document.getSelection()?.removeAllRanges()
    document.getElementById("message")?.focus()
  }

  const toEnd = useCallback(() => {
    const el = list.current
    if (!el) return
    el.scrollTo({ top: el.scrollHeight })
    // Known here, so a list that shrank and grew at once does not read as the person moving up.
    lastTop.current = el.scrollTop
  }, [])
  const follow = useCallback(() => {
    if (stick.current) toEnd()
  }, [toEnd])

  useLayoutEffect(follow, [follow, entries, session.pending, session.queue.length])

  const isOpen = session.status === "running" || session.status === "waiting"
  const typingCommand = attachments.length === 0 && commandOf(text.trim()) !== null
  const query = commandQuery(text)
  const matches = query !== null && session.commands.length > 0 ? matchCommands(session.commands, query) : null
  // Arrow keys pick a command on a keyboard; on the phone a tap does.
  const [active, setActive] = useState(0)
  const pick = (command: string) => {
    setText(`/${command} `)
    setActive(0)
  }
  // While running, a message joins the queue, as typed in the terminal.
  const canSend = isOpen && !session.pending
  // Sent or queued: a second tap would compact twice.
  const compacting =
    session.queue.some((m) => m.text === "/compact") ||
    (session.status === "running" && entries?.findLast((e) => e.kind === "user")?.text === "/compact")
  const canResume = !isOpen && !session.live_in_terminal

  // On a keyboard the box takes the typing: when a session opens, and from anywhere outside a field.
  // Not on a phone, where focusing pops the keyboard over the conversation.
  useEffect(() => {
    if (!canSend || isTouch()) return
    document.getElementById("message")?.focus()
  }, [sessionId, canSend])
  useEffect(() => {
    if (isTouch()) return
    function takeTyping(event: KeyboardEvent) {
      if (event.ctrlKey || event.metaKey || event.altKey || event.key.length !== 1 || event.key === " ") return
      const target = event.target instanceof Element ? event.target : null
      if (target?.closest("input, textarea, select, [contenteditable='true']")) return
      if (document.querySelector("[role=dialog], [role=menu], [role=alertdialog]")) return
      const box = document.getElementById("message")
      if (box instanceof HTMLTextAreaElement && !box.disabled) box.focus()
    }
    window.addEventListener("keydown", takeTyping)
    return () => window.removeEventListener("keydown", takeTyping)
  }, [])

  // A finished turn on screen counts as read, on every device; a hidden tab or a pending request does not.
  const unread = session.status === "waiting" && !session.pending && !session.seen
  const working = session.status === "running" && !session.pending
  const running = useMemo(() => (working && entries ? runningTools(entries) : new Set<ChatEntry>()), [working, entries])
  // A shell command with no result yet holds the turn in the foreground, as in the terminal.
  const foreground = [...running].some((entry) => entry.tool === "Bash")
  const last = entries?.at(-1)?.kind
  const thinking = running.size === 0 && (last === "user" || last === "tool_result")
  useEffect(() => {
    if (!foreground) return
    const onKey = (event: KeyboardEvent) => {
      if (!event.ctrlKey || event.key.toLowerCase() !== "b") return
      // Firefox opens the bookmarks on Ctrl+B.
      event.preventDefault()
      void api.background(session.id).then(onChange, () => toast.error("Não deu para mandar ao segundo plano."))
    }
    window.addEventListener("keydown", onKey)
    return () => window.removeEventListener("keydown", onKey)
  }, [foreground, session.id, onChange])
  useEffect(() => {
    if (!unread) return
    function see() {
      if (document.visibilityState !== "visible") return
      // Best effort: a failure only leaves the amber mark, and the next turn retries.
      api.see(sessionId).then(onChange, () => undefined)
    }
    see()
    document.addEventListener("visibilitychange", see)
    return () => document.removeEventListener("visibilitychange", see)
  }, [sessionId, unread, session.waiting_since]) // eslint-disable-line react-hooks/exhaustive-deps

  // Opening a paused session means wanting to talk to it: resume once, without a click.
  const autoResumed = useRef<string | null>(null)
  useEffect(() => {
    // Decided once, as the page opens: a session paused here afterwards must stay paused.
    if (autoResumed.current === sessionId) return
    autoResumed.current = sessionId
    // An archived one is opened to read; resuming would bring it back to the board.
    if (!canResume || session.archived) return
    // Deferred: the effect body must not set state (toggle does). Not cleared, so a re-render keeps it.
    setTimeout(() => void toggle(), 0)
  })

  async function attach(files: Iterable<File>) {
    const read = await readAttachments(files)
    setAttachments((current) => withAttachments(current, read))
  }

  // A command that needs a target waits in the box; the rest go now, leaving the draft alone.
  async function runCommand(command: string, typeMore: boolean) {
    setMore(false)
    if (typeMore) {
      // A draft stays, after the command: it may be the target already.
      setText(text.trim() ? `${command}${text.trimStart()}` : command)
      document.getElementById("message")?.focus()
      return
    }
    try {
      const queued = session.status === "running"
      onChange(await api.send(session.id, command))
      // A queued one shows in the queue and enters the conversation when the CLI picks it up.
      if (!queued)
        setEntries((current) => [
          ...(current ?? []),
          { kind: "user", text: command, at: new Date().toISOString(), tool: null },
        ])
      stick.current = true
    } catch {
      toast.error("O comando não foi. Tente de novo.")
    }
  }

  async function send(now = false) {
    setMore(false)
    const typed = text.trim()
    const attached = attachments
    if (!typed && attached.length === 0) return
    const command = attached.length === 0 ? commandOf(typed) : null
    if (command !== null) return runShell(command)
    const quoted = quote
    const sent = withQuote(quoted, typed)
    setSending(true)
    setRevising(false)
    setText("")
    setAttachments([])
    setQuote(null)
    // Whoever sends wants to see it land, even after scrolling up to read.
    stick.current = true
    const said: ChatEntry = {
      kind: "user",
      text: sent,
      at: new Date().toISOString(),
      tool: null,
      images: attached.flatMap(({ media_type, data }) => (media_type ? [{ media_type, data }] : [])),
      files: attached.flatMap(({ name, media_type }) => (media_type ? [] : [{ name, path: "" }])),
    }
    // On screen right away: reopening the CLI can take seconds. A queued one shows in the queue.
    if (session.status !== "running") setEntries((current) => [...(current ?? []), said])
    try {
      onChange(await api.send(session.id, sent, attached, now))
      // A queued message changes no entry, and the box just shrank: go to the end once it lays out.
      requestAnimationFrame(toEnd)
    } catch {
      setEntries((current) => current && current.filter((entry) => entry !== said))
      // The box is locked while sending, so nothing newer can be overwritten.
      setText(typed)
      setAttachments(attached)
      setQuote(quoted)
      toast.error("A mensagem não foi. Tente de novo.")
    } finally {
      setSending(false)
    }
  }

  async function readQueue() {
    try {
      onChange(await api.readQueue(session.id))
    } catch {
      toast.error("Não deu para ler a fila agora. Tente de novo.")
    }
  }

  async function cancelQueued(messageId: string) {
    try {
      onChange(await api.cancelQueued(session.id, messageId))
    } catch {
      toast.error("Não deu para tirar da fila. Tente de novo.")
    }
  }

  // Out of the queue and back in the box, ahead of a draft if there is one.
  async function editQueued(message: QueuedMessage) {
    try {
      onChange(await api.cancelQueued(session.id, message.id))
    } catch {
      toast.error("Não deu para tirar da fila. Tente de novo.")
      return
    }
    setText(text.trim() ? `${message.text}\n\n${text}` : message.text)
    document.getElementById("message")?.focus()
  }

  async function runShell(command: string) {
    if (!command) return
    setSending(true)
    setText("")
    stick.current = true
    try {
      // The run shows up through the event stream, and updates in place as it prints.
      onChange(await api.runCommand(session.id, command))
      requestAnimationFrame(toEnd)
    } catch {
      setText(`!${command}`)
      toast.error("O comando não rodou. Tente de novo.")
    } finally {
      setSending(false)
    }
  }

  const stopCommand = useCallback(
    async (runId: string) => {
      try {
        onChange(await api.stopCommand(sessionId, runId))
      } catch {
        toast.error("Não deu para parar o comando. Tente de novo.")
      }
    },
    [sessionId, onChange],
  )

  async function background() {
    try {
      onChange(await api.background(session.id))
    } catch {
      toast.error("Não deu para mandar ao segundo plano.")
    }
  }

  async function interrupt() {
    try {
      onChange(await api.interrupt(session.id))
    } catch {
      toast.error("Não deu para parar. Tente de novo.")
    }
  }

  async function toggle() {
    setToggling(true)
    try {
      onChange(isOpen ? await api.pause(session.id) : await api.resume(session.id))
    } catch (error) {
      toast.error(
        error instanceof ApiError && error.code === "live_in_terminal"
          ? liveHint
          : isOpen
            ? "Não deu para pausar. Tente de novo."
            : "Não deu para retomar. Tente de novo.",
      )
    } finally {
      setToggling(false)
    }
  }

  return (
    <div
      ref={screen}
      className="relative flex h-dvh w-full min-w-0 flex-col bg-background"
      onDragOver={(event) => {
        if (!event.dataTransfer.types.includes("Files")) return
        // Without this the browser opens the dropped file in place of the cockpit.
        event.preventDefault()
        event.dataTransfer.dropEffect = canSend ? "copy" : "none"
        if (canSend) setDropping(true)
      }}
      onDragLeave={(event) => {
        if (!event.currentTarget.contains(event.relatedTarget as Node | null)) setDropping(false)
      }}
      onDrop={(event) => {
        if (!event.dataTransfer.types.includes("Files")) return
        event.preventDefault()
        setDropping(false)
        if (canSend && !sending) void attach(event.dataTransfer.files)
      }}
    >
      {dropping && (
        <div
          aria-hidden
          className="pointer-events-none absolute inset-0 z-50 flex items-center justify-center bg-primary/5 ring-2 ring-primary ring-inset"
        >
          <p className="rounded-md bg-background px-3 py-2 text-sm font-medium shadow-sm">Solte para anexar</p>
        </div>
      )}
      <header className={cn("flex items-center gap-2 border-b px-2 pt-[env(safe-area-inset-top)]", column)}>
        <BackLink />
        <div className="min-w-0 flex-1 py-2 max-md:text-center">
          <h1 className="truncate text-base font-semibold">{session.title}</h1>
          <div className="flex items-center gap-3 overflow-hidden text-xs whitespace-nowrap text-muted-foreground max-md:justify-center">
            <span className="inline-flex shrink-0 items-center gap-1.5 text-foreground">
              <StatusMark status={session.status} />
              {/* The phone row drops "você" so the folder keeps a readable name. */}
              <span className="max-sm:hidden">{statusLabel[session.status]}</span>
              <span className="sm:hidden">{statusLabel[session.status].replace(/ você$/, "")}</span>
            </span>
            <ContextTag percent={session.context_percent} />
            <span
              // With the context shown the phone row cuts the folder to "c…"; the menu still names it.
              className={cn(
                "min-w-[7ch] truncate font-mono",
                session.context_percent !== null && !contextFull(session.context_percent) && "max-sm:hidden",
              )}
            >
              {folderName(session.cwd)}
            </span>
            <AccountTag account={session.account} />
            {session.origin === "terminal" && <TerminalTag live={session.live_in_terminal} />}
          </div>
        </div>
        <SessionMenu
          session={session}
          onChange={onChange}
          pause={{ running: isOpen, busy: toggling || session.live_in_terminal, onToggle: toggle }}
        />
        <Button
          variant="ghost"
          size="icon"
          className="size-11 shrink-0 max-md:hidden"
          aria-label={isOpen ? "Pausar sessão" : "Retomar sessão"}
          onClick={toggle}
          disabled={toggling || session.live_in_terminal}
        >
          {isOpen ? <PauseIcon /> : <PlayIcon />}
        </Button>
      </header>

      {session.status === "crashed" && (
        <p role="alert" className={cn("border-b bg-destructive/10 px-4 py-3 text-sm text-destructive", column)}>
          A sessão caiu. Retome para continuar de onde parou.
        </p>
      )}
      {session.context_percent !== null && contextFull(session.context_percent) && (
        <ContextWarning
          percent={session.context_percent}
          compacting={compacting}
          onCompact={canSend ? () => runCommand("/compact", false) : undefined}
          className={column}
        />
      )}
      {session.status === "paused" && (
        <p className={cn("border-b bg-muted px-4 py-3 text-sm text-muted-foreground", column)}>
          {session.live_in_terminal
            ? `Aberta no terminal. ${liveHint}`
            : session.archived
              ? "Arquivada: fora do painel. Retome para continuar, e ela volta."
              : session.origin === "terminal"
                ? "Sessão do terminal. Retome para continuar por aqui."
                : "Pausada. Retome para continuar."}
        </p>
      )}

      <div
        ref={list}
        onScroll={(event) => {
          const el = event.currentTarget
          const left = el.scrollHeight - el.scrollTop - el.clientHeight
          // Any move up lets go: text being written would pull the reader back on every piece.
          stick.current = left < 2 || (el.scrollTop >= lastTop.current && (stick.current || left < 80))
          lastTop.current = el.scrollTop
        }}
        // relative: an absolute child (an sr-only label) stays clipped here instead of stretching the page.
        className={cn("relative flex flex-1 flex-col gap-3 overflow-x-hidden overflow-y-auto p-4", column)}
      >
        {entries === null ? (
          <ConversationSkeleton />
        ) : entries.length === 0 ? (
          <p className="m-auto text-sm text-muted-foreground">Nada nesta conversa ainda.</p>
        ) : (
          <Entries entries={entries} running={running} onStop={stopCommand} />
        )}
        {entries !== null && <Writing sessionId={session.id} onGrow={follow} />}
        {session.queue.length > 0 && (
          <Queue
            queue={session.queue}
            onReadNow={session.status === "running" ? readQueue : undefined}
            onCancel={session.status === "running" ? cancelQueued : undefined}
            onEdit={session.status === "running" ? editQueued : undefined}
          />
        )}
      </div>

      <footer className="relative border-t pb-[env(safe-area-inset-bottom)]">
        {session.pending?.tool === PLAN_TOOL ? (
          <div className={floating}>
            <div className={cn("space-y-3 bg-warning/10 p-4", column)}>
              <div>
                <p className="text-sm font-medium">Plano pronto. Aprovar?</p>
                <p className="text-sm text-muted-foreground">Depois de aprovar, segue em {modes[0].label}.</p>
              </div>
              <PermissionActions
                key={session.pending.id}
                session={session}
                onChange={onChange}
                size="lg"
                onDeny={() => setRevising(true)}
              />
            </div>
          </div>
        ) : session.pending?.questions.length ? (
          <Questions key={session.pending.id} session={session} onChange={onChange} className={column} />
        ) : session.pending ? (
          <div className={floating}>
            <div
              className={cn("space-y-3 p-4", column, session.pending.dangerous ? "bg-destructive/10" : "bg-warning/10")}
            >
              <p className="text-sm font-medium">
                {session.pending.dangerous ? "Comando perigoso. Quer mesmo permitir?" : "Pede permissão para rodar:"}
              </p>
              <code className="block max-h-32 overflow-auto rounded-md bg-card px-3 py-2 font-mono text-xs break-all">
                {session.pending.summary}
              </code>
              <PermissionActions key={session.pending.id} session={session} onChange={onChange} size="lg" />
            </div>
          </div>
        ) : null}
        {!session.pending?.questions.length && (
          <form
            // With a request open the PC shows only the card; the phone keeps the box under the floating one.
            className={cn("flex flex-wrap items-end gap-2 p-3", column, session.pending && "md:hidden")}
            onSubmit={(event) => {
              event.preventDefault()
              void send()
            }}
          >
            {session.status === "running" && (
              <TurnStatus session={session} thinking={thinking} onBackground={foreground ? background : undefined} />
            )}
            <BackgroundTasks tasks={session.tasks} />
            <WorkStatus session={session} />
            {matches ? (
              <SlashCommands matches={matches} active={Math.min(active, matches.length - 1)} onPick={pick} />
            ) : (
              more && (
                <SessionSettings
                  id="more-options"
                  session={session}
                  onChange={onChange}
                  onCommand={canSend ? runCommand : undefined}
                >
                  <Button
                    type="button"
                    variant="outline"
                    size="sm"
                    className="h-11 gap-1.5 whitespace-nowrap sm:h-8"
                    disabled={!canSend || sending || attachments.length >= MAX_ATTACHMENTS}
                    onClick={() => picker.current?.click()}
                  >
                    <PaperclipIcon aria-hidden />
                    Anexar arquivo
                  </Button>
                </SessionSettings>
              )
            )}
            {selected && canSend ? (
              <QuoteButton onQuote={quoteSelected} />
            ) : (
              quote && <QuoteCard quote={quote} onRemove={() => setQuote(null)} />
            )}
            <AttachmentList
              items={attachments}
              onRemove={(index) => setAttachments((current) => current.filter((_, i) => i !== index))}
            />
            {typingCommand ? (
              <p className="flex w-full items-center gap-1 text-xs text-muted-foreground">
                <TerminalIcon aria-hidden className="size-3" />
                Roda direto na pasta da sessão. Ao terminar, o Claude analisa.
              </p>
            ) : (
              session.status === "running" &&
              (text.trim() || attachments.length > 0) && (
                // The phone has no Ctrl+Enter hint, so the bolt says what it does here.
                <p className="flex w-full items-center gap-1 text-xs text-muted-foreground md:[@media(pointer:fine)]:hidden">
                  <ZapIcon aria-hidden className="size-3" />
                  Para o que está rodando e envia agora.
                </p>
              )
            )}
            <input
              ref={picker}
              type="file"
              multiple
              hidden
              data-testid="file-picker"
              onChange={(event) => {
                if (event.target.files) void attach(event.target.files)
                event.target.value = ""
              }}
            />
            {/* Attach, mode, model, effort and commands fold behind one button: the conversation needs the room.
                On the phone the session menu has the mode, model and effort. */}
            <Button
              type="button"
              variant="ghost"
              size="icon-lg"
              className="relative size-11 max-md:rounded-full max-md:bg-muted"
              aria-label={
                more
                  ? "Fechar opções"
                  : session.permission_mode === "auto" && !mobile
                    ? "Mais opções (modo Auto ativo)"
                    : "Mais opções"
              }
              aria-expanded={more}
              aria-controls="more-options"
              onClick={() => setMore((v) => !v)}
            >
              <PlusIcon className={cn("transition-transform motion-reduce:transition-none", more && "rotate-45")} />
              {!more && !mobile && session.permission_mode === "auto" && (
                <span aria-hidden className="absolute top-1.5 right-1.5 size-2 rounded-full bg-warning" />
              )}
            </Button>
            <label htmlFor="message" className="sr-only">
              Mensagem
            </label>
            <Textarea
              id="message"
              value={text}
              onChange={(event) => {
                setText(event.target.value)
                setActive(0)
              }}
              onPaste={(event) => {
                const files = [...event.clipboardData.files]
                if (files.length === 0) return
                event.preventDefault()
                void attach(files)
              }}
              onFocus={() => {
                stick.current = true
                toEnd()
              }}
              onKeyDown={(event) => {
                if (matches?.length && (event.key === "ArrowDown" || event.key === "ArrowUp")) {
                  event.preventDefault()
                  const step = event.key === "ArrowDown" ? 1 : -1
                  setActive(
                    (current) => (Math.min(current, matches.length - 1) + step + matches.length) % matches.length,
                  )
                  return
                }
                if (
                  matches?.length &&
                  (event.key === "Tab" || (event.key === "Enter" && !event.shiftKey && !isTouch()))
                ) {
                  event.preventDefault()
                  pick(matches[Math.min(active, matches.length - 1)])
                  return
                }
                // On a phone Enter breaks the line; sending is the button.
                if (event.key === "Enter" && !event.shiftKey && !isTouch()) {
                  event.preventDefault()
                  const cut = session.status === "running" && (event.ctrlKey || event.metaKey) && !typingCommand
                  // With nothing typed, cutting the turn is what lets the queue go now.
                  if (cut && !text.trim() && attachments.length === 0 && session.queue.length > 0) void readQueue()
                  else void send(cut)
                }
              }}
              disabled={!canSend || sending}
              autoFocus={revising}
              rows={1}
              // One line centred in the 44px box: text-base on the phone, text-sm from md.
              className="max-h-40 min-h-11 flex-1 resize-none py-2.5 max-md:rounded-3xl max-md:px-4 md:py-3"
              placeholder={
                revising && canSend
                  ? "O que mudar no plano?"
                  : quote && canSend
                    ? "Escreva sobre o trecho"
                    : session.pending
                      ? "Responda o pedido acima"
                      : session.status === "running"
                        ? "Entra na fila"
                        : canSend
                          ? "Responder"
                          : toggling
                            ? "Retomando…"
                            : "Retome a sessão para responder"
              }
            />
            {session.status === "running" &&
              ((text.trim() || attachments.length > 0) && !typingCommand ? (
                <Button
                  type="button"
                  variant="outline"
                  size="icon-lg"
                  className="size-11"
                  aria-label="Parar e enviar agora"
                  title="Parar e enviar agora (Ctrl+Enter)"
                  disabled={!canSend || sending}
                  onClick={() => void send(true)}
                >
                  <ZapIcon />
                </Button>
              ) : (
                <Button
                  type="button"
                  variant="outline"
                  size="icon-lg"
                  className="size-11 max-md:border-destructive/50 max-md:bg-destructive/10 max-md:text-destructive"
                  aria-label="Parar"
                  onClick={interrupt}
                >
                  <SquareIcon className="max-md:fill-current" />
                </Button>
              ))}
            <Button
              type="submit"
              size="icon-lg"
              className="size-11 max-md:rounded-full"
              aria-label="Enviar"
              disabled={!canSend || sending || (!text.trim() && attachments.length === 0)}
            >
              <SendIcon />
            </Button>
          </form>
        )}
      </footer>
    </div>
  )
}
