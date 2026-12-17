"use client"

import { cn } from "cn"
import { LoaderCircleIcon, PaperclipIcon } from "lucide-react"
import { useEffect, useRef, useState } from "react"

import { Button } from "@/components/ui/button"
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog"
import { Checkbox } from "@/components/ui/checkbox"
import { Label } from "@/components/ui/label"
import { Sheet, SheetContent, SheetDescription, SheetHeader, SheetTitle } from "@/components/ui/sheet"
import { Textarea } from "@/components/ui/textarea"
import { useIsMobile } from "@/hooks/use-mobile"
import { type Account, accountLabel, api, ApiError, type Attachment, type Session } from "@/lib/api"

import { AttachmentList, MAX_ATTACHMENTS, readAttachments, withAttachments } from "./attachments"
import { FolderPicker } from "./folder-picker"

const failure: Record<string, string> = {
  invalid_folder: "Essa pasta não existe nesta máquina. Confira o caminho.",
  not_a_repo: "Essa pasta não é um repositório git. Desmarque a cópia isolada ou escolha outra.",
  worktree_unavailable: "O git não criou a cópia isolada. Confira o repositório nessa pasta.",
  attachments_unavailable: "O cockpit não tem onde guardar os anexos. Tire os anexos e tente de novo.",
  unreachable: "O cockpit não respondeu. Confira se o servidor está rodando.",
  unknown_account: "Essa conta não existe nesta máquina. Escolha outra.",
}

const allAccounts: Account[] = ["work", "personal"]

export function NewSessionDialog({
  open,
  onOpenChange,
  onCreated,
  sessions,
}: {
  open: boolean
  onOpenChange: (open: boolean) => void
  onCreated: (session: Session) => void
  sessions: Session[]
}) {
  const [cwd, setCwd] = useState("")
  const [account, setAccount] = useState<Account>("work")
  // A machine may log in to one account only; until the server answers, both are offered.
  const [accounts, setAccounts] = useState<Account[]>(allAccounts)
  const [prompt, setPrompt] = useState("")
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const [isolated, setIsolated] = useState(false)
  const [attachments, setAttachments] = useState<Attachment[]>([])
  const picker = useRef<HTMLInputElement>(null)
  // One per submission, kept across retries: a repeat gets back the session the first one made.
  const requestId = useRef("")
  const mobile = useIsMobile()

  // A different request now: it must not get back the session an earlier one made.
  useEffect(() => {
    requestId.current = ""
  }, [cwd, prompt, account, isolated, attachments])

  useEffect(() => {
    if (!open) return
    let alive = true
    api.accounts().then(
      (found) => {
        if (!alive || found.length === 0) return
        setAccounts(found)
        setAccount((current) => (found.includes(current) ? current : found[0]))
      },
      // Not knowing only keeps both choices; the server still refuses one it does not have.
      () => undefined,
    )
    return () => {
      alive = false
    }
  }, [open])

  async function create() {
    setError(null)
    setBusy(true)
    requestId.current ||= crypto.randomUUID()
    try {
      const session = await api.create({
        cwd: cwd.trim(),
        account,
        prompt: prompt.trim(),
        isolated,
        attachments,
        requestId: requestId.current,
      })
      requestId.current = ""
      setPrompt("")
      setAttachments([])
      onCreated(session)
    } catch (caught) {
      const code = caught instanceof ApiError ? caught.code : "unreachable"
      setError(failure[code] ?? failure.unreachable)
    } finally {
      setBusy(false)
    }
  }

  const content = (
    <>
      <form
        id="new-session"
        className="min-w-0 space-y-4"
        onSubmit={(event) => {
          event.preventDefault()
          void create()
        }}
      >
        <div className="min-w-0 space-y-1.5">
          <Label htmlFor="cwd">Pasta</Label>
          {open && (
            <FolderPicker
              id="cwd"
              value={cwd}
              sessions={sessions}
              invalid={error?.startsWith("Essa pasta")}
              onChange={(path, owner) => {
                setCwd(path)
                if (owner && accounts.includes(owner)) setAccount(owner)
              }}
            />
          )}
        </div>
        {/* The whole row is the target: the box alone is too small for a finger. */}
        <label htmlFor="isolated" className="flex min-h-11 cursor-pointer items-start gap-3">
          <Checkbox
            id="isolated"
            data-hit-area="own"
            checked={isolated}
            onCheckedChange={(checked) => setIsolated(checked === true)}
            className="mt-0.5"
          />
          <span className="space-y-0.5">
            <span className="block text-sm font-medium">Cópia isolada</span>
            <span className="block text-sm text-muted-foreground">
              Branch própria em .claude/worktrees. Sua pasta fica como está.
            </span>
          </span>
        </label>
        {accounts.length > 1 && (
          <fieldset className="space-y-1.5">
            <legend className="text-sm font-medium">Conta</legend>
            <div className="grid grid-cols-2 gap-2">
              {accounts.map((option) => (
                <Button
                  key={option}
                  type="button"
                  variant="outline"
                  aria-pressed={account === option}
                  onClick={() => setAccount(option)}
                  className={cn(
                    account === option &&
                      "border-primary bg-primary/10 hover:bg-primary/15 dark:border-primary dark:bg-primary/15 dark:hover:bg-primary/20",
                  )}
                >
                  {accountLabel[option]}
                </Button>
              ))}
            </div>
          </fieldset>
        )}
        <div className="space-y-1.5">
          <Label htmlFor="prompt">Primeira mensagem</Label>
          <Textarea
            id="prompt"
            value={prompt}
            onChange={(event) => setPrompt(event.target.value)}
            rows={3}
            className="max-h-48 overflow-y-auto"
            required
          />
        </div>
        <div>
          <Button
            type="button"
            variant="outline"
            size="sm"
            className="h-11 gap-1.5 sm:h-8"
            disabled={busy || attachments.length >= MAX_ATTACHMENTS}
            onClick={() => picker.current?.click()}
          >
            <PaperclipIcon aria-hidden />
            Anexar arquivo
          </Button>
          <input
            ref={picker}
            type="file"
            multiple
            hidden
            data-testid="new-session-file-picker"
            onChange={(event) => {
              const files = event.target.files
              if (files)
                void readAttachments(files).then((read) => setAttachments((current) => withAttachments(current, read)))
              event.target.value = ""
            }}
          />
          <AttachmentList
            items={attachments}
            onRemove={(index) => setAttachments((current) => current.filter((_, i) => i !== index))}
          />
        </div>
        {error && (
          <p role="alert" className="text-sm text-destructive">
            {error}
          </p>
        )}
      </form>
      <DialogFooter className="sticky bottom-0 mb-0 bg-popover pb-[max(1rem,env(safe-area-inset-bottom))]">
        <Button variant="outline" onClick={() => onOpenChange(false)}>
          Cancelar
        </Button>
        <Button type="submit" form="new-session" disabled={busy || !cwd.trim() || !prompt.trim()}>
          {busy && <LoaderCircleIcon className="animate-spin" />}
          {busy ? "Criando…" : "Criar sessão"}
        </Button>
      </DialogFooter>
    </>
  )

  if (mobile)
    return (
      <Sheet open={open} onOpenChange={onOpenChange}>
        <SheetContent
          side="bottom"
          showCloseButton={false}
          className="max-h-[calc(100dvh-2rem)] gap-4 overflow-y-auto rounded-t-3xl px-4 pt-2 pb-0 outline-none"
          // Focusing the first field would open the keyboard over the folders.
          onOpenAutoFocus={(event) => {
            event.preventDefault()
            if (event.currentTarget instanceof HTMLElement) event.currentTarget.focus()
          }}
        >
          <div aria-hidden className="mx-auto h-1.5 w-10 shrink-0 rounded-full bg-border" />
          <SheetHeader className="p-0">
            <SheetTitle className="text-xl">Nova sessão</SheetTitle>
            <SheetDescription className="sr-only">
              Escolha a pasta, a conta e o que a sessão deve fazer primeiro.
            </SheetDescription>
          </SheetHeader>
          {content}
        </SheetContent>
      </Sheet>
    )

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      {/* A tall dialog (long message, attachments) scrolls inside the screen, its button always reachable. */}
      <DialogContent className="max-h-[calc(100dvh-2rem)] overflow-y-auto pb-0">
        <DialogHeader>
          <DialogTitle>Nova sessão</DialogTitle>
          <DialogDescription>Escolha a pasta, a conta e o que a sessão deve fazer primeiro.</DialogDescription>
        </DialogHeader>
        {content}
      </DialogContent>
    </Dialog>
  )
}
