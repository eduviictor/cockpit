import { toast } from "sonner"

import { api, ApiError, type Session } from "@/lib/api"

import { liveHint } from "./status"

type Apply = (session: Session) => void

export function failure(error: unknown, fallback: string) {
  toast.error(error instanceof ApiError && error.code === "live_in_terminal" ? liveHint : fallback)
}

// Undone from the toast, not confirmed up front.
export async function archiveSession(id: string, archived: boolean, apply: Apply) {
  try {
    apply(await api.archive(id, archived))
    if (archived)
      toast.success("Sessão arquivada", {
        description: "Ela sai do painel até você retomar.",
        action: { label: "Desfazer", onClick: () => void archiveSession(id, false, apply) },
      })
    else toast.success("Sessão de volta ao painel")
  } catch (error) {
    failure(error, archived ? "Não deu para arquivar. Tente de novo." : "Não deu para desarquivar. Tente de novo.")
  }
}

// The session moving to or from the top says it worked; only a failure speaks.
export async function pinSession(id: string, pinned: boolean, apply: Apply) {
  try {
    apply(await api.pin(id, pinned))
  } catch (error) {
    failure(error, pinned ? "Não deu para fixar. Tente de novo." : "Não deu para desafixar. Tente de novo.")
  }
}

// True once the session is gone, even if an earlier tap already deleted it.
export async function deleteSession(id: string): Promise<boolean> {
  try {
    await api.remove(id)
  } catch (error) {
    if (!(error instanceof ApiError && error.code === "session_not_found")) {
      failure(error, "Não deu para apagar. Tente de novo.")
      return false
    }
  }
  toast.success("Sessão apagada")
  return true
}
