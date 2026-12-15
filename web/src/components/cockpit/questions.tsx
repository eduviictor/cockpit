"use client"

import { cn } from "cn"
import { CheckIcon } from "lucide-react"
import { useId, useState } from "react"
import { toast } from "sonner"

import { Button } from "@/components/ui/button"
import { Textarea } from "@/components/ui/textarea"
import { api, ApiError, type Question, type Session } from "@/lib/api"

const failure: Record<string, string> = {
  stale_permission: "Essa pergunta já foi respondida.",
  unreachable: "O cockpit não respondeu. Confira se o servidor está rodando.",
}

type Choice = { picked: string[]; other: string; otherOpen: boolean }

const empty: Choice = { picked: [], other: "", otherOpen: false }

export function answerOf(question: Question, choice: Choice): string {
  const other = choice.otherOpen ? choice.other.trim() : ""
  if (!question.multi_select) return choice.picked[0] ?? other
  return [...choice.picked, ...(other ? [other] : [])].join(", ")
}

export function Questions({
  session,
  onChange,
  className,
}: {
  session: Session
  onChange: (session: Session) => void
  className?: string
}) {
  const pending = session.pending
  const questions = pending?.questions ?? []
  const [step, setStep] = useState(0)
  const [choices, setChoices] = useState<Choice[]>(() => questions.map(() => empty))
  const [busy, setBusy] = useState(false)
  const otherId = useId()
  if (!pending || questions.length === 0) return null

  const question = questions[step]
  const choice = choices[step]
  const last = step === questions.length - 1
  const answered = questions.every((q, i) => answerOf(q, choices[i]) !== "")

  function update(next: Choice) {
    setChoices((all) => all.map((c, i) => (i === step ? next : c)))
  }

  function pick(label: string) {
    if (question.multi_select) {
      const picked = choice.picked.includes(label)
        ? choice.picked.filter((l) => l !== label)
        : [...choice.picked, label]
      update({ ...choice, picked })
      return
    }
    update({ ...choice, picked: [label], otherOpen: false })
    // A single choice is the whole answer, so the next question comes up by itself.
    if (!last) setStep(step + 1)
  }

  function toggleOther() {
    const otherOpen = !choice.otherOpen
    update({ ...choice, otherOpen, picked: question.multi_select ? choice.picked : [] })
  }

  async function send(allow: boolean) {
    if (!pending) return
    setBusy(true)
    try {
      onChange(
        allow
          ? await api.answerQuestions(
              session.id,
              pending.id,
              Object.fromEntries(questions.map((q, i) => [q.question, answerOf(q, choices[i])])),
            )
          : await api.answer(session.id, pending.id, false),
      )
    } catch (error) {
      const code = error instanceof ApiError ? error.code : "unreachable"
      toast.error(failure[code] ?? "Não deu para responder. Tente de novo.")
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className={cn("flex max-h-[60dvh] flex-col gap-3 bg-warning/10 p-4", className)}>
      <div className="space-y-1">
        {(questions.length > 1 || question.header) && (
          <p className="flex items-center gap-2 text-sm text-muted-foreground">
            {questions.length > 1 && (
              <span>
                Pergunta {step + 1} de {questions.length}
              </span>
            )}
            {question.header && (
              <span className="rounded-md border bg-card px-1.5 py-0.5 text-xs text-foreground">{question.header}</span>
            )}
          </p>
        )}
        <p className="font-medium">{question.question}</p>
        {question.multi_select && <p className="text-sm text-muted-foreground">Escolha uma ou mais</p>}
      </div>

      <div
        role={question.multi_select ? "group" : "radiogroup"}
        aria-label={question.question}
        className="-mx-1 min-h-0 space-y-2 overflow-y-auto px-1"
      >
        {question.options.map((option) => {
          const checked = choice.picked.includes(option.label)
          return (
            <button
              key={option.label}
              type="button"
              role={question.multi_select ? "checkbox" : "radio"}
              aria-checked={checked}
              disabled={busy}
              onClick={() => pick(option.label)}
              className={cn(
                "flex min-h-12 w-full items-start gap-3 rounded-md border bg-card px-3 py-2.5 text-left",
                "hover:bg-accent focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none",
                checked && "border-primary bg-primary/10 hover:bg-primary/15",
              )}
            >
              <Mark checked={checked} square={question.multi_select} />
              <span className="min-w-0 flex-1">
                <span className="block text-sm font-medium">{option.label}</span>
                {option.description && (
                  <span className="block text-sm text-muted-foreground">{option.description}</span>
                )}
              </span>
            </button>
          )
        })}
        <button
          type="button"
          aria-expanded={choice.otherOpen}
          disabled={busy}
          onClick={toggleOther}
          className={cn(
            "flex min-h-12 w-full items-center gap-3 rounded-md border border-dashed border-foreground/30 bg-card/50 px-3 py-2.5 text-left text-sm",
            "hover:bg-accent focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none",
            choice.otherOpen && "border-primary bg-primary/10",
          )}
        >
          <Mark checked={choice.otherOpen} square={question.multi_select} />
          Outra resposta
        </button>
        {choice.otherOpen && (
          // The options scroll inside the footer, so the field would open below the fold.
          <div className="space-y-1.5" ref={(el) => el?.scrollIntoView({ block: "nearest" })}>
            <label htmlFor={otherId} className="text-sm font-medium">
              Sua resposta
            </label>
            <Textarea
              id={otherId}
              rows={2}
              autoFocus
              value={choice.other}
              onChange={(event) => update({ ...choice, other: event.target.value })}
              className="bg-card text-base md:text-sm"
            />
          </div>
        )}
      </div>

      <div className="flex gap-2">
        {step > 0 && (
          <Button variant="ghost" size="lg" disabled={busy} onClick={() => setStep(step - 1)}>
            Voltar
          </Button>
        )}
        <Button variant="outline" size="lg" disabled={busy} onClick={() => send(false)}>
          Pular
        </Button>
        {last ? (
          <Button size="lg" className="flex-1" disabled={busy || !answered} onClick={() => send(true)}>
            Responder
          </Button>
        ) : (
          <Button
            size="lg"
            className="flex-1"
            disabled={busy || answerOf(question, choice) === ""}
            onClick={() => setStep(step + 1)}
          >
            Continuar
          </Button>
        )}
      </div>
    </div>
  )
}

function Mark({ checked, square }: { checked: boolean; square: boolean }) {
  return (
    <span
      aria-hidden
      className={cn(
        "mt-0.5 flex size-4 shrink-0 items-center justify-center border border-input bg-background",
        square ? "rounded-sm" : "rounded-full",
        checked && "border-primary bg-primary text-primary-foreground",
      )}
    >
      {checked && <CheckIcon className="size-3" />}
    </span>
  )
}
