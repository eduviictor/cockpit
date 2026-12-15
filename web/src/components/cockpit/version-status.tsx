"use client"

import { DownloadIcon, LoaderCircleIcon } from "lucide-react"
import { useCallback, useEffect, useRef, useState } from "react"
import { toast } from "sonner"

import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
  AlertDialogTrigger,
} from "@/components/ui/alert-dialog"
import { Button } from "@/components/ui/button"
import { onResync } from "@/hooks/use-sessions"
import { api, ApiError, type Version } from "@/lib/api"

// The deploy marks itself "updating" within seconds (it may wait out the watchdog's check).
// Still nothing after this means it never started.
const START_MS = 3 * 60_000

type Pending = { from: string; since: number; sawDeploy: boolean }

export function VersionStatus() {
  const [version, setVersion] = useState<Version | null>(null)
  const [pending, setPending] = useState<Pending | null>(null)
  const pendingRef = useRef<Pending | null>(null)

  const track = (next: Pending | null) => {
    pendingRef.current = next
    setPending(next)
  }

  const load = useCallback(async () => {
    let next: Version | null
    try {
      next = await api.version()
    } catch {
      // The API is down for a few seconds while the new version starts.
      if (pendingRef.current) track({ ...pendingRef.current, sawDeploy: true })
      return
    }
    // null: not run as a service, there is nothing to show.
    setVersion(next)
    if (!next) return
    const wait = pendingRef.current
    if (!wait) return
    if (next.updating) return track({ ...wait, sawDeploy: true })
    const done = next.running !== wait.from || wait.sawDeploy
    if (done && next.last_failed) return track(null)
    if (done) {
      track(null)
      toast.success(`Atualizado para ${next.running}`)
      // The page itself came from the old version.
      setTimeout(() => window.location.reload(), 1200)
      return
    }
    if (Date.now() - wait.since > START_MS) {
      track(null)
      toast.error("A atualização não começou. Tente de novo.")
    }
  }, [])

  useEffect(() => {
    const first = setTimeout(() => void load(), 0)
    const stop = onResync(() => void load())
    return () => {
      clearTimeout(first)
      stop()
    }
  }, [load])

  const busy = pending !== null || version?.updating === true

  useEffect(() => {
    const timer = setInterval(() => void load(), busy ? 3000 : 60_000)
    return () => clearInterval(timer)
  }, [busy, load])

  if (!version) return null

  async function update() {
    if (!version) return
    track({ from: version.running, since: Date.now(), sawDeploy: false })
    try {
      await api.update()
    } catch (error) {
      if (error instanceof ApiError && error.code === "update_in_progress") return
      track(null)
      toast.error("Não deu para atualizar. Tente de novo.")
    }
  }

  if (busy)
    return (
      <p aria-live="polite" className="flex min-h-11 items-center gap-2 text-sm text-muted-foreground sm:min-h-8">
        <LoaderCircleIcon aria-hidden className="size-4 animate-spin" />
        Atualizando…
      </p>
    )

  const outdated = version.latest !== null && version.latest !== version.running
  if (!outdated && !version.last_failed)
    return (
      <p className="flex min-h-11 items-center gap-2 text-sm whitespace-nowrap text-muted-foreground sm:min-h-8">
        <span aria-hidden className="ml-[5px] size-2 shrink-0 rounded-full bg-success" />
        Atualizado
        <span className="font-mono text-xs">{version.running.slice(0, 7)}</span>
      </p>
    )

  const target = (version.latest ?? version.running).slice(0, 7)
  return (
    <div className="min-w-0 flex-1">
      <div className="flex items-center gap-2">
        <span
          aria-hidden
          className={
            version.last_failed
              ? "ml-[5px] size-2 shrink-0 rounded-full bg-destructive"
              : "ml-[5px] size-2 shrink-0 rounded-full bg-warning"
          }
        />
        <span className="text-sm whitespace-nowrap" title={`Rodando ${version.running.slice(0, 7)}`}>
          {version.last_failed ? "Falhou" : "Nova versão"}
        </span>
        <AlertDialog>
          <AlertDialogTrigger asChild>
            <Button variant="outline" size="sm" className="ml-auto h-11 whitespace-nowrap sm:h-8">
              <DownloadIcon />
              {version.last_failed ? "Tentar de novo" : "Atualizar"}
            </Button>
          </AlertDialogTrigger>
          <AlertDialogContent>
            <AlertDialogHeader>
              <AlertDialogTitle>Atualizar para {target}?</AlertDialogTitle>
              <AlertDialogDescription>
                Instala a versão mais nova da main. Se ela falhar, a atual continua. As sessões abertas por aqui pausam
                e voltam com Retomar.
              </AlertDialogDescription>
            </AlertDialogHeader>
            <AlertDialogFooter>
              <AlertDialogCancel className="min-h-11 sm:min-h-8">Cancelar</AlertDialogCancel>
              <AlertDialogAction className="min-h-11 sm:min-h-8" onClick={update}>
                Atualizar
              </AlertDialogAction>
            </AlertDialogFooter>
          </AlertDialogContent>
        </AlertDialog>
      </div>
      {version.last_failed && <p className="mt-1 text-xs text-muted-foreground">A versão anterior continua.</p>}
    </div>
  )
}
