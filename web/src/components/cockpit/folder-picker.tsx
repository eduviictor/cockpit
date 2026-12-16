"use client"

import { cn } from "cn"
import { CheckIcon, ChevronLeftIcon, ChevronRightIcon, FolderIcon, FolderSearchIcon } from "lucide-react"
import { useEffect, useState } from "react"

import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { Skeleton } from "@/components/ui/skeleton"
import { useIsMobile } from "@/hooks/use-mobile"
import { type Account, api, type FolderListing, type Session } from "@/lib/api"

type Known = { path: string; account: Account }
type Browse = { status: "loading" } | { status: "error" } | { status: "ready"; listing: FolderListing }

// Folders that already had a session, newest first: where the next one most likely starts.
export function knownFolders(sessions: Session[]): Known[] {
  const seen = new Map<string, Known>()
  for (const s of [...sessions].sort((a, b) => b.updated_at.localeCompare(a.updated_at)))
    if (!seen.has(s.cwd)) seen.set(s.cwd, { path: s.cwd, account: s.account })
  return [...seen.values()]
}

const nameOf = (path: string) => path.split("/").filter(Boolean).pop() ?? path
const parentOf = (path: string) => path.slice(0, path.lastIndexOf("/")) || "/"

const row =
  "flex min-h-11 w-full items-center gap-3 px-3 py-2 text-left hover:bg-accent focus-visible:bg-accent focus-visible:outline-none"

export function FolderPicker({
  id,
  value,
  onChange,
  sessions,
  invalid,
}: {
  id: string
  value: string
  onChange: (path: string, account?: Account) => void
  sessions: Session[]
  invalid?: boolean
}) {
  const mobile = useIsMobile()
  const known = knownFolders(sessions)
  const [browse, setBrowse] = useState<Browse | null>(null)
  const query = value.trim().toLowerCase()
  const shown = known.filter((k) => k.path.toLowerCase().includes(query))
  const accountOf = (path: string) => known.find((k) => k.path === path)?.account

  async function open(path?: string) {
    setBrowse({ status: "loading" })
    try {
      setBrowse({ status: "ready", listing: await api.folders(path) })
    } catch {
      setBrowse({ status: "error" })
    }
  }

  function startBrowsing() {
    const start = value.trim() || (known[0] && parentOf(known[0].path))
    void open(start || undefined)
  }

  // With no session yet there is nothing to suggest, so it opens on the home folder.
  const [home, setHome] = useState<Browse>({ status: "loading" })
  const empty = known.length === 0
  useEffect(() => {
    if (!empty || home.status !== "loading") return
    api.folders().then(
      (listing) => setHome({ status: "ready", listing }),
      () => setHome({ status: "error" }),
    )
  }, [empty, home.status])
  const shownBrowse = browse ?? (empty ? home : null)

  const typed = (
    <Input
      id={id}
      value={value}
      onChange={(event) => onChange(event.target.value)}
      aria-invalid={invalid || undefined}
      placeholder="Ou digite o caminho"
      autoComplete="off"
      autoCapitalize="none"
      autoCorrect="off"
      spellCheck={false}
      className="font-mono placeholder:font-sans"
      required
    />
  )

  return (
    <div className="min-w-0 space-y-2">
      {!mobile && typed}
      <div className="overflow-hidden rounded-md border bg-card">
        {shownBrowse === null ? (
          <>
            {/* On the phone, four whole rows (52px and the lines between), never one cut in half. */}
            <div className="max-h-44 overflow-y-auto max-md:max-h-[212px] max-md:snap-y max-md:snap-mandatory">
              <ul aria-label="Pastas com sessão" className="divide-y">
                {shown.map((k) => (
                  <li key={k.path} className="snap-start">
                    <button type="button" className={row} onClick={() => onChange(k.path, k.account)}>
                      <FolderIcon aria-hidden className="size-4 shrink-0 text-muted-foreground" />
                      <span className="min-w-0 flex-1">
                        <span className="block truncate text-sm font-medium">{nameOf(k.path)}</span>
                        <span className="block truncate text-left font-mono text-xs text-muted-foreground [direction:rtl]">
                          <bdi>{k.path}</bdi>
                        </span>
                      </span>
                      {k.path === value && <CheckIcon aria-label="Escolhida" className="size-4 shrink-0" />}
                    </button>
                  </li>
                ))}
              </ul>
            </div>
            <button type="button" className={cn(row, "border-t text-sm")} onClick={startBrowsing}>
              <FolderSearchIcon aria-hidden className="size-4 shrink-0 text-muted-foreground" />
              Procurar outra pasta
            </button>
          </>
        ) : (
          <div className="max-h-56 overflow-y-auto">
            <BrowseList
              browse={shownBrowse}
              canGoBack={known.length > 0}
              onBack={() => setBrowse(null)}
              onOpen={open}
              onUse={(path) => {
                onChange(path, accountOf(path))
                setBrowse(null)
              }}
            />
          </div>
        )}
      </div>
      {mobile && typed}
    </div>
  )
}

function BrowseList({
  browse,
  canGoBack,
  onBack,
  onOpen,
  onUse,
}: {
  browse: Browse
  canGoBack: boolean
  onBack: () => void
  onOpen: (path?: string) => void
  onUse: (path: string) => void
}) {
  if (browse.status === "loading")
    return (
      <div aria-busy className="space-y-2 p-3">
        <Skeleton className="h-8 w-full" />
        <Skeleton className="h-8 w-full" />
        <Skeleton className="h-8 w-full" />
      </div>
    )
  if (browse.status === "error")
    return (
      <div role="alert" className="space-y-2 p-3 text-sm">
        <p>Não deu para abrir esta pasta.</p>
        <Button type="button" variant="outline" onClick={() => onOpen()}>
          Voltar para a pasta pessoal
        </Button>
      </div>
    )
  const { listing } = browse
  const up = listing.parent
  return (
    <div>
      <div className="sticky top-0 flex items-center gap-1 border-b bg-card p-1">
        {up ? (
          <Button
            type="button"
            variant="ghost"
            size="icon"
            className="size-11 shrink-0"
            aria-label="Pasta de cima"
            onClick={() => onOpen(up)}
          >
            <ChevronLeftIcon />
          </Button>
        ) : (
          canGoBack && (
            <Button
              type="button"
              variant="ghost"
              size="icon"
              className="size-11 shrink-0"
              aria-label="Voltar para as pastas com sessão"
              onClick={onBack}
            >
              <ChevronLeftIcon />
            </Button>
          )
        )}
        <span className="min-w-0 flex-1 truncate px-2 text-left font-mono text-xs [direction:rtl]" title={listing.path}>
          <bdi>{listing.path}</bdi>
        </span>
        <Button type="button" variant="outline" size="sm" className="h-11 shrink-0" onClick={() => onUse(listing.path)}>
          Usar esta
        </Button>
      </div>
      {listing.folders.length === 0 ? (
        <p className="p-3 text-sm text-muted-foreground">Nenhuma subpasta aqui.</p>
      ) : (
        <ul aria-label="Subpastas" className="divide-y">
          {listing.folders.map((name) => (
            <li key={name}>
              <button type="button" className={cn(row, "text-sm")} onClick={() => onOpen(`${listing.path}/${name}`)}>
                <FolderIcon aria-hidden className="size-4 shrink-0 text-muted-foreground" />
                <span className="min-w-0 flex-1 truncate">{name}</span>
                <ChevronRightIcon aria-hidden className="size-4 shrink-0 text-muted-foreground" />
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}
