// Mirrors api/src/cockpit/core/models.py. The Next dev server proxies /api to 127.0.0.1:8787.
export type Account = "work" | "personal"
export type SessionStatus = "running" | "waiting" | "paused" | "crashed"
export type Origin = "cockpit" | "terminal"
export type EntryKind = "user" | "assistant" | "tool_use" | "tool_result" | "notice" | "command"

export type QuestionOption = { label: string; description: string }
export type Question = { question: string; header: string; options: QuestionOption[]; multi_select: boolean }

export type PermissionRequest = {
  id: string
  tool: string
  summary: string
  dangerous: boolean
  // Filled when Claude asks multiple-choice questions instead of asking to run a tool.
  questions: Question[]
  // What "allow always" would cover for this session (e.g. "uv run pytest:*"); empty when not offered.
  rules: string[]
}

// A shell or subagent the CLI is running, as the terminal lists them.
export type BackgroundTask = { id: string; kind: "shell" | "agent" | "other"; description: string; started_at: string }

export type QueuedMessage = { id: string; text: string }

export type Session = {
  id: string
  title: string
  cwd: string
  account: Account
  status: SessionStatus
  claude_session_id: string | null
  pending: PermissionRequest | null
  last_activity: string
  error: string | null
  created_at: string
  updated_at: string
  waiting_since: string | null
  origin: Origin
  live_in_terminal: boolean
  permission_mode: PermissionMode
  model: ModelChoice | null
  effort: Effort | null
  tasks: BackgroundTask[]
  commands: string[]
  handoff: Handoff | null
  archived: boolean
  pinned: boolean
  // A finished turn the user already read; a pending request never counts.
  seen: boolean
  // Share of the context window in use after the last turn; null until a turn ends in this opening.
  context_percent: number | null
  // Messages sent while running that the CLI has not picked up yet, oldest first.
  queue: QueuedMessage[]
  turn_started_at: string | null
  turn_tokens: number
}

export type McpStatus = "connected" | "failed" | "needs-auth" | "pending" | "disabled"
export type McpServer = { name: string; status: McpStatus; error: string | null }

// How the last turn closed: "Pronto?" (ready, plus what is missing) and "Você precisa:" (todo).
export type Handoff = { ready: boolean | null; note: string; todo: string[] }

export type PlanUsage = {
  account: Account
  window: "five_hour" | "seven_day"
  used_pct: number
  resets_at: string | null
}

export type FileChange = "modified" | "added" | "deleted" | "renamed" | "untracked"
export type ChangedFile = { path: string; change: FileChange; added: number | null; removed: number | null }
export type PullRequest = { number: number; url: string; state: string; checks: "pass" | "fail" | "pending" | null }
export type Changes = { repo: boolean; branch: string | null; files: ChangedFile[]; pr: PullRequest | null }

export type FolderListing = { path: string; parent: string | null; folders: string[] }

export type PermissionMode = "default" | "acceptEdits" | "plan" | "auto"
export type ModelChoice = "opus" | "sonnet" | "haiku"
export type Effort = "low" | "medium" | "high" | "xhigh" | "max"

// The tool that hands a finished plan over for approval.
export const PLAN_TOOL = "ExitPlanMode"

export type EntryImage = { media_type: string; data: string }
export type EntryFile = { name: string; path: string }

export type ChatEntry = {
  kind: EntryKind
  text: string
  at: string
  tool: string | null
  // Pairs a tool with its result: parallel ones finish out of order.
  tool_use_id?: string | null
  // A tool's raw input (command, path); text says what it does in words.
  detail?: string | null
  // Attached by the person, or read by a tool (a screenshot).
  images?: EntryImage[]
  files?: EntryFile[]
  // A `!command` run in the session's folder: text is the command, detail its output so far.
  run?: CommandRun | null
}

export type CommandRun = { id: string; running: boolean; exit_code: number | null; stopped: boolean }

// removed: the session was deleted, so the page drops it.
export type SessionEvent = { session: Session; entry: ChatEntry | null; removed?: boolean }

// A piece of the message being written; start replaces what came before.
export type TextEvent = { session_id: string; text: string; start: boolean }

export type ApiErrorCode =
  | "session_not_found"
  | "agent_not_found"
  | "rules_too_large"
  | "rules_not_supported"
  | "invalid_rules"
  | "settings_not_supported"
  | "invalid_settings"
  | "not_supervised"
  | "update_in_progress"
  | "invalid_folder"
  | "invalid_state"
  | "stale_permission"
  | "danger_confirmation_required"
  | "live_in_terminal"
  | "setting_unavailable"
  | "unreachable"

// An agent is a program of the user's own (outside this repo) that the cockpit only reads; see the README.
export type AgentStatus = "ok" | "failing" | "stopped"
export type Agent = {
  id: string
  name: string
  description: string
  status: AgentStatus
  last_run: string | null
  failing_since: string | null
  interval_minutes: number
  alerts_today: number
  seen_today: number
  has_settings: boolean
}
export type AgentAlert = {
  sent_at: string
  author: string
  place: string
  link: string
  summary: string
  category: string
}
// rules: null when the agent declares no rules file, "" when the file does not exist yet.
// rules_hint: a line the agent gives about its rules format; rules_unreadable: the file exists but could not be read.
export type AgentDetail = Agent & {
  alerts: AgentAlert[]
  rules: string | null
  rules_hint: string
  rules_unreadable: boolean
}

// The form an agent declares for its settings: the cockpit draws it by field type and knows nothing else.
export type SettingsOption = { value: string; label: string }
export type SettingsField = {
  key: string
  label: string
  type: "text" | "longtext" | "number" | "toggle" | "choice" | "multi" | "tags" | "time_window" | "weekdays" | "list"
  help?: string
  optional?: boolean
  options?: SettingsOption[]
  item?: SettingsField[]
  min?: number
  max?: number
}
export type SettingsSection = { key: string; title: string; help?: string; source?: boolean; fields: SettingsField[] }
export type SettingsValues = Record<string, Record<string, unknown>>
export type AgentSettings = { sections: SettingsSection[]; values: SettingsValues; unreadable: boolean }

export class ApiError extends Error {
  // field: which setting the server refused, as a dotted path ("email.folders.0.name")
  constructor(
    readonly code: ApiErrorCode,
    readonly field?: string,
  ) {
    super(code)
  }
}

async function request<T>(path: string, body?: unknown, method?: "DELETE"): Promise<T> {
  let response: Response
  try {
    response = await fetch(`/api${path}`, {
      method: method ?? (body === undefined ? "GET" : "POST"),
      headers: body === undefined ? undefined : { "content-type": "application/json" },
      body: body === undefined ? undefined : JSON.stringify(body),
      cache: "no-store",
    })
  } catch {
    throw new ApiError("unreachable")
  }
  if (!response.ok) {
    const payload = (await response.json().catch(() => ({}))) as { error?: ApiErrorCode; field?: string }
    throw new ApiError(payload.error ?? "unreachable", payload.field)
  }
  if (response.status === 204) return null as T
  return (await response.json()) as T
}

export type Version = { running: string; latest: string | null; updating: boolean; last_failed: boolean }

export const api = {
  sessions: () => request<Session[]>("/sessions"),
  conversation: (id: string) => request<ChatEntry[]>(`/sessions/${id}/conversation`),
  create: ({
    attachments = [],
    requestId,
    ...input
  }: {
    cwd: string
    account: Account
    prompt: string
    isolated?: boolean
    attachments?: Attachment[]
    requestId?: string
  }) => request<Session>("/sessions", { ...input, request_id: requestId, ...attachmentsBody(attachments) }),
  // now: cut the running turn and read this message right away, as Ctrl+Enter does in the terminal.
  send: (id: string, text: string, attachments: Attachment[] = [], now = false) =>
    request<Session>(`/sessions/${id}/messages`, {
      text,
      images: [],
      ...attachmentsBody(attachments),
      ...(now && { now }),
    }),
  answer: (id: string, requestId: string, allow: boolean, confirmDangerous = false, remember = false) =>
    request<Session>(`/sessions/${id}/permission`, {
      request_id: requestId,
      allow,
      confirm_dangerous: confirmDangerous,
      remember,
    }),
  usage: () => request<PlanUsage[]>("/usage"),
  agents: () => request<Agent[]>("/agents"),
  agent: (id: string, days: 1 | 7 = 1) => request<AgentDetail>(`/agents/${encodeURIComponent(id)}?days=${days}`),
  agentSettings: (id: string) => request<AgentSettings>(`/agents/${encodeURIComponent(id)}/settings`),
  saveSettings: (id: string, values: SettingsValues) =>
    request<null>(`/agents/${encodeURIComponent(id)}/settings`, { values }),
  saveRules: (id: string, text: string) => request<null>(`/agents/${encodeURIComponent(id)}/rules`, { text }),
  accounts: () => request<Account[]>("/accounts"),
  folders: (path?: string) => request<FolderListing>(path ? `/folders?path=${encodeURIComponent(path)}` : "/folders"),
  pushKey: () => request<{ key: string } | null>("/push/key"),
  subscribePush: (subscription: PushDevice) => request<null>("/push/subscribe", subscription),
  unsubscribePush: (endpoint: string) => request<null>("/push/unsubscribe", { endpoint }),
  answerQuestions: (id: string, requestId: string, answers: Record<string, string>) =>
    request<Session>(`/sessions/${id}/answers`, { request_id: requestId, answers }),
  changes: (id: string) => request<Changes>(`/sessions/${id}/changes`),
  changeMode: (id: string, mode: PermissionMode) => request<Session>(`/sessions/${id}/mode`, { mode }),
  changeModel: (id: string, model: ModelChoice | null) => request<Session>(`/sessions/${id}/model`, { model }),
  changeEffort: (id: string, effort: Effort | null) => request<Session>(`/sessions/${id}/effort`, { effort }),
  interrupt: (id: string) => request<Session>(`/sessions/${id}/interrupt`, {}),
  readQueue: (id: string) => request<Session>(`/sessions/${id}/queue/read`, {}),
  cancelQueued: (id: string, messageId: string) =>
    request<Session>(`/sessions/${id}/queue/${encodeURIComponent(messageId)}/cancel`, {}),
  background: (id: string) => request<Session>(`/sessions/${id}/background`, {}),
  runCommand: (id: string, command: string) => request<Session>(`/sessions/${id}/commands`, { command }),
  stopCommand: (id: string, runId: string) =>
    request<Session>(`/sessions/${id}/commands/${encodeURIComponent(runId)}/stop`, {}),
  pause: (id: string) => request<Session>(`/sessions/${id}/pause`, {}),
  resume: (id: string) => request<Session>(`/sessions/${id}/resume`, {}),
  restart: (id: string) => request<Session>(`/sessions/${id}/restart`, {}),
  mcpServers: (id: string) => request<McpServer[]>(`/sessions/${id}/mcp`),
  archive: (id: string, archived: boolean) => request<Session>(`/sessions/${id}/archive`, { archived }),
  remove: (id: string) => request<null>(`/sessions/${id}`, undefined, "DELETE"),
  pin: (id: string, pinned: boolean) => request<Session>(`/sessions/${id}/pin`, { pinned }),
  see: (id: string) => request<Session>(`/sessions/${id}/seen`, {}),
  rename: (id: string, title: string) => request<Session>(`/sessions/${id}/title`, { title }),
  update: () => request<{ ok: boolean }>("/update", {}),
  version: () => request<Version | null>("/version"),
}

export const folderName = (cwd: string) => cwd.split("/").filter(Boolean).pop() ?? cwd

const plain = (text: string) =>
  text
    .normalize("NFD")
    .replace(/[\u0300-\u036f]/g, "")
    .toLowerCase()

// Title, folder or last activity, ignoring case and accents: "migracao" finds "Migração".
export function matchesSearch(session: Session, query: string): boolean {
  const words = plain(query).split(/\s+/).filter(Boolean)
  const haystack = plain(`${session.title} ${session.cwd} ${session.last_activity}`)
  return words.every((word) => haystack.includes(word))
}

export const accountLabel: Record<Account, string> = { work: "Trabalho", personal: "Pessoal" }

// An image (media_type set) goes to Claude as is; any other file is saved where Claude reads it.
export type Attachment = { name: string; size: number; data: string; media_type: string | null; preview: string | null }

function attachmentsBody(attachments: Attachment[]) {
  const images = attachments.flatMap(({ media_type, data }) => (media_type ? [{ media_type, data }] : []))
  const files = attachments.flatMap(({ name, media_type, data }) => (media_type ? [] : [{ name, data }]))
  return { ...(images.length > 0 && { images }), ...(files.length > 0 && { files }) }
}

export type PushDevice = { endpoint: string; p256dh: string; auth: string }
