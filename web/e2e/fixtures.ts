import { readFileSync } from "node:fs"
import path from "node:path"

import type { Page, Route } from "@playwright/test"

// A fixed "now" keeps waiting times stable in tests and screenshots.
export const NOW = new Date("2026-12-06T14:00:00Z")
const ago = (minutes: number) => new Date(NOW.getTime() - minutes * 60_000).toISOString()

type Fixture = Record<string, unknown>

// Real volume: what the CLI reports for a session with plugins and skills.
const commands = [
  "add-dir",
  "agents",
  "bug",
  "clear",
  "compact",
  "config",
  "context",
  "cost",
  "doctor",
  "export",
  "help",
  "hooks",
  "init",
  "install-github-app",
  "login",
  "logout",
  "mcp",
  "memory",
  "model",
  "permissions",
  "pr-comments",
  "recap",
  "release-notes",
  "review",
  "security-review",
  "status",
  "todos",
  "upgrade",
  "usage",
  "fluxo",
  "pm",
  "caveman",
  "caveman-commit",
  "ponytail",
  "ponytail-review",
  "simplify",
  "code-review",
  "memory-capture",
  "memory-continue",
  "frontend-design",
  "dataviz",
]

function session(over: Fixture): Fixture {
  return {
    claude_session_id: "c-1",
    pending: null,
    last_activity: "",
    error: null,
    created_at: ago(120),
    updated_at: ago(1),
    waiting_since: null,
    origin: "cockpit",
    live_in_terminal: false,
    permission_mode: "default",
    model: null,
    effort: null,
    seen: false,
    pinned: false,
    tasks: [],
    commands,
    handoff: null,
    context_percent: null,
    queue: [],
    turn_started_at: null,
    turn_tokens: 0,
    ...over,
  }
}

export const sessions = [
  session({
    id: "bot",
    title: "Contrato do bot pool",
    cwd: "/home/dev/work/loja-bot",
    account: "work",
    status: "waiting",
    pending: {
      id: "p-bot",
      tool: "Bash",
      summary: "git push --force origin main",
      dangerous: true,
      questions: [],
      rules: [],
    },
    waiting_since: ago(41),
  }),
  session({
    id: "evals",
    title: "Tela de evals: modo escuro",
    cwd: "/home/dev/vitrine",
    account: "personal",
    status: "waiting",
    last_activity: "Terminou: modo escuro pronto",
    waiting_since: ago(14),
    handoff: {
      ready: true,
      note: "o PR #18 está pronto para mergear.",
      todo: ['Dizer "mergeia" para juntar o PR #18 à main', "Tocar em Atualizar no rodapé do menu", "Testar no iPhone"],
    },
  }),
  session({
    id: "lida",
    title: "Limpar branches antigas",
    cwd: "/home/dev/cockpit",
    account: "personal",
    status: "waiting",
    last_activity: "Apaguei 12 branches já mergeadas",
    waiting_since: ago(90),
    seen: true,
    handoff: { ready: true, note: null, todo: [] },
  }),
  session({
    id: "selo",
    title: "Selo de status no card",
    cwd: "/home/dev/cockpit",
    account: "personal",
    status: "waiting",
    last_activity: "Prints prontos",
    waiting_since: ago(5),
    handoff: {
      ready: false,
      note: "o product-design ainda precisa revisar os prints de 390 e 1440 com o volume real de sessões",
      todo: ["Responder se o selo vai também no topo da conversa"],
    },
  }),
  session({
    id: "webhook",
    title: "Webhook de pagamentos",
    cwd: "/home/dev/work/loja-api",
    account: "work",
    status: "waiting",
    pending: {
      id: "p-webhook",
      tool: "Bash",
      summary: "uv run pytest tests/webhooks",
      dangerous: false,
      questions: [],
      rules: ["uv run pytest:*"],
    },
    waiting_since: ago(2),
  }),
  session({
    id: "deploy",
    title: "Deploy do Estúdio",
    cwd: "/home/dev/catalogo",
    account: "personal",
    status: "crashed",
    error: "ProcessError",
    last_activity: "A sessão caiu",
    waiting_since: ago(6),
  }),
  session({
    id: "codex",
    title: "Captura do Codex",
    cwd: "/home/dev/uptime",
    account: "personal",
    status: "running",
    last_activity: "Rodando os testes de captura",
    turn_started_at: ago(1.2),
    turn_tokens: 3400,
    tasks: [
      { id: "t-dev", kind: "shell", description: "npm run dev na porta 3456", started_at: ago(41) },
      { id: "t-suite", kind: "shell", description: "Roda a suíte de captura com pytest -x", started_at: ago(6) },
      { id: "t-review", kind: "agent", description: "Revisa o diff do parser do Codex", started_at: ago(3) },
    ],
  }),
  session({
    id: "pr",
    title: "Revisar PR #412",
    cwd: "/home/dev/work/loja-api",
    account: "work",
    status: "running",
    last_activity: "Lendo o diff (14 arquivos)",
  }),
  session({
    id: "gree",
    title: "Vários aparelhos na mesma rede",
    cwd: "/home/dev/agenda",
    account: "personal",
    status: "paused",
    last_activity: "Pausada",
  }),
  session({
    id: "term-live",
    title: "Revisão do PR #3612",
    cwd: "/home/dev/work/site-institucional",
    account: "work",
    status: "paused",
    origin: "terminal",
    live_in_terminal: true,
    last_activity: "Sessão do terminal",
    updated_at: ago(3),
  }),
  session({
    id: "term-old",
    title: "Fluxo de importação de planilha",
    cwd: "/home/dev/work/site-institucional",
    account: "work",
    status: "paused",
    origin: "terminal",
    last_activity: "Sessão do terminal",
    updated_at: ago(300),
  }),
]

// Real volume seen on the owner's machine: 36 terminal sessions over ~10 folders, 2 open now.
const terminalFolders = [
  ["site-institucional", "work"],
  ["loja-api", "work"],
  ["loja-bot", "work"],
  ["billing-api", "work"],
  ["infra", "work"],
  ["dev", "personal"],
  ["vitrine", "personal"],
  ["uptime", "personal"],
  ["agenda", "personal"],
  ["catalogo", "personal"],
] as const
const terminalTitles = [
  "Cobrança recorrente de dezembro",
  "Revisão do PR #3612",
  "Fluxo de importação de planilha",
  "Prazo de entrega do pedido",
  "Atualização de issues e reexecução",
  "Regra de arredondamento do pagamento",
  "Problema de áudio no fone",
  "Comparação da loja com o bot de atendimento",
  "Workflow corporativo em sistema",
]
export const manyTerminal = Array.from({ length: 36 }, (_, i) => {
  const [folder, account] = terminalFolders[i % terminalFolders.length]
  return session({
    id: `term-${i}`,
    title: terminalTitles[i % terminalTitles.length],
    cwd: `/home/dev/${account === "work" ? "work/" : ""}${folder}`,
    account,
    status: "paused",
    origin: "terminal",
    live_in_terminal: i < 2,
    last_activity: "Sessão do terminal",
    updated_at: ago(5 + i * 37),
  })
})

export const conversation = [
  { kind: "user", text: "Valide a assinatura do webhook de pagamentos.", at: ago(20), tool: null },
  { kind: "assistant", text: "Vou ler o handler e os testes atuais antes de mudar.", at: ago(19), tool: null },
  {
    kind: "tool_use",
    text: "Lendo pagamento.py",
    at: ago(19),
    tool: "Read",
    detail: "Read src/webhooks/pagamento.py",
  },
  { kind: "tool_result", text: "def handle(payload): ...", at: ago(19), tool: null },
  {
    kind: "tool_use",
    text: "Ver o que mudou no handler",
    at: ago(10),
    tool: "Bash",
    detail: "git -C /home/dev/work/loja-api diff --stat -- src/webhooks",
  },
  { kind: "tool_result", text: " src/webhooks/pagamento.py | 12 ++++++++----", at: ago(10), tool: null },
  {
    kind: "assistant",
    text: "Adicionei a checagem HMAC. Agora quero rodar os testes.\n\n**O que mudou:**\n- `handle()` compara com `hmac.compare_digest`\n- assinatura errada responde **401**\n\n| Cenário | Assinatura | Resposta | Tempo |\n| --- | --- | --- | --- |\n| Pagamento aprovado | válida | 200 | 41 ms |\n| Pagamento aprovado | errada | 401 | 3 ms |\n| Pagamento estornado reenviado pelo banco | válida | 200 | 52 ms |\n\nPR aberto: https://github.com/exemplo/loja-api/pull/142\n\n<b>html cru fica texto</b>",
    at: ago(3),
    tool: null,
  },
]

// Real volume: a long session full of tool calls.
export const longConversation = Array.from({ length: 30 }, (_, i) => [
  {
    kind: "assistant",
    text: `Passo ${i + 1}: vou conferir o próximo arquivo do módulo de cobrança.`,
    at: ago(60 - i),
    tool: null,
  },
  {
    kind: "tool_use",
    text: `Lendo step_${i + 1}.py`,
    at: ago(60 - i),
    tool: "Read",
    detail: `Read src/billing/step_${i + 1}.py`,
  },
  { kind: "tool_result", text: "def run(): ...", at: ago(60 - i), tool: null },
]).flat()

export type Api = { list?: Fixture[] | "error"; posts: { url: string; body: unknown }[] }

const base = { running: "df706b9f8c20", latest: "df706b9f8c20", updating: false, last_failed: false }
export const versions = {
  atualizado: base,
  nova: { ...base, latest: "a1b2c3d4e5f6" },
  atualizando: { ...base, latest: "a1b2c3d4e5f6", updating: true },
  falhou: { ...base, latest: "a1b2c3d4e5f6", last_failed: true },
}
export type VersionFixture = (typeof versions)[keyof typeof versions]

// Real volume: the personal account's servers, one of each state.
export const mcpServers = [
  { name: "github", status: "connected", error: null },
  { name: "playwright", status: "connected", error: null },
  { name: "context-mode", status: "connected", error: null },
  { name: "basic-memory", status: "connected", error: null },
  { name: "slack", status: "needs-auth", error: null },
  {
    name: "jira",
    status: "failed",
    error: 'MCP server "jira" connection timed out after 30000ms while waiting for the initialize response',
  },
  { name: "chrome-devtools", status: "pending", error: null },
  { name: "linear", status: "disabled", error: null },
]

export async function mockApi(
  page: Page,
  options: {
    list?: Fixture[] | "error"
    conversation?: unknown[] | "hang"
    version?: VersionFixture
    pushKey?: string
    usage?: Fixture[]
    changes?: Fixture | "error"
    mcp?: Fixture[] | "error"
    accounts?: string[]
    agents?: Fixture[] | "error"
    agent?: Fixture | "error" | "missing"
    settings?: Fixture
  } = {},
) {
  // A copy: settings posted in one test must not leak into the next.
  const list = options.list ?? sessions
  const api: Api = { list: Array.isArray(list) ? structuredClone(list) : list, posts: [] }
  await page.clock.setFixedTime(NOW)
  await page.route("**/api/version", (route) => route.fulfill({ json: options.version ?? null }))
  await page.route("**/api/folders**", (route) => {
    const path = new URL(route.request().url()).searchParams.get("path") ?? "/home"
    const folders = folderTree[path]
    if (!folders) return route.fulfill({ status: 400, json: { error: "invalid_folder" } })
    const parent = path === "/home" ? null : path.slice(0, path.lastIndexOf("/"))
    return route.fulfill({ json: { path, parent, folders } })
  })
  await page.route("**/api/usage", (route) => route.fulfill({ json: options.usage ?? [] }))
  await page.route("**/api/agents**", (route: Route) => {
    const request = route.request()
    const url = new URL(request.url())
    if (request.method() === "POST") {
      api.posts.push({ url: url.pathname, body: request.postDataJSON() })
      return route.fulfill({ status: 204, body: "" })
    }
    if (url.pathname.endsWith("/settings")) {
      if (!options.settings) return route.fulfill({ status: 409, json: { error: "settings_not_supported" } })
      return route.fulfill({ json: options.settings })
    }
    if (url.pathname === "/api/agents") {
      if (options.agents === "error") return route.fulfill({ status: 500, json: {} })
      return route.fulfill({ json: options.agents ?? [] })
    }
    if (options.agent === "error") return route.fulfill({ status: 500, json: {} })
    if (!options.agent || options.agent === "missing")
      return route.fulfill({ status: 404, json: { error: "agent_not_found" } })
    return route.fulfill({ json: options.agent })
  })
  await page.route("**/api/accounts", (route) => route.fulfill({ json: options.accounts ?? ["work", "personal"] }))
  await page.route("**/api/push/**", (route: Route) => {
    const request = route.request()
    if (request.method() === "GET") return route.fulfill({ json: options.pushKey ? { key: options.pushKey } : null })
    api.posts.push({ url: new URL(request.url()).pathname, body: request.postDataJSON() })
    return route.fulfill({ status: 204, body: "" })
  })
  await page.route("**/api/events", (route) =>
    route.fulfill({ status: 200, contentType: "text/event-stream", body: "" }),
  )
  await page.route("**/api/sessions**", async (route: Route) => {
    const request = route.request()
    if (request.method() === "DELETE") {
      api.posts.push({ url: new URL(request.url()).pathname, body: { deleted: true } })
      return route.fulfill({ status: 204, body: "" })
    }
    const url = new URL(request.url())
    if (request.method() === "POST") {
      const body = request.postDataJSON() as Fixture
      api.posts.push({ url: url.pathname, body })
      if (url.pathname === "/api/sessions") {
        const error = body.isolated ? "not_a_repo" : "invalid_folder"
        return route.fulfill({ status: 400, json: { error } })
      }
      const id = url.pathname.split("/")[3]
      const current = (api.list as Fixture[]).find((s) => s.id === id) ?? {}
      if (url.pathname.endsWith("/mode"))
        return route.fulfill({ json: Object.assign(current, { permission_mode: body.mode }) })
      if (url.pathname.endsWith("/model")) return route.fulfill({ json: Object.assign(current, { model: body.model }) })
      if (url.pathname.endsWith("/seen")) return route.fulfill({ json: Object.assign(current, { seen: true }) })
      if (url.pathname.endsWith("/effort"))
        return route.fulfill({ json: Object.assign(current, { effort: body.effort }) })
      if (url.pathname.endsWith("/pause")) return route.fulfill({ json: { ...current, status: "paused" } })
      if (url.pathname.endsWith("/pin")) return route.fulfill({ json: { ...current, pinned: body.pinned } })
      if (url.pathname.endsWith("/archive"))
        return route.fulfill({ json: { ...current, archived: body.archived, status: "paused" } })
      if (url.pathname.endsWith("/restart"))
        return route.fulfill({ json: { ...current, pending: null, status: "waiting" } })
      if (url.pathname.endsWith("/title")) return route.fulfill({ json: { ...current, title: body.title } })
      return route.fulfill({ json: { ...current, pending: null, status: "running", waiting_since: null } })
    }
    if (url.pathname.endsWith("/mcp")) {
      if (options.mcp === "error") return route.fulfill({ status: 409, json: { error: "setting_unavailable" } })
      return route.fulfill({ json: options.mcp ?? mcpServers })
    }
    if (url.pathname.endsWith("/changes")) {
      if (options.changes === "error") return route.fulfill({ status: 502, body: "" })
      return route.fulfill({ json: options.changes ?? changes })
    }
    if (url.pathname.endsWith("/artifact"))
      return route.fulfill({ contentType: "text/html; charset=utf-8", body: artifactPage })
    if (url.pathname.endsWith("/conversation")) {
      if (options.conversation === "hang") return
      return route.fulfill({ json: options.conversation ?? conversation })
    }
    if (api.list === "error") return route.fulfill({ status: 502, body: "" })
    return route.fulfill({ json: api.list })
  })
  return api
}

// Cockpit sessions plus the real-volume terminal list, without the two small terminal samples.
export const fullBoard = [...sessions.filter((s) => s.origin !== "terminal"), ...manyTerminal]

// A browser with Web Push, stubbed: headless Chromium has no push service to subscribe to.
export type PushStub = { permission: NotificationPermission; answer?: NotificationPermission; subscribed?: boolean }

export async function stubPush(page: Page, stub: PushStub) {
  await page.addInitScript((stub: PushStub) => {
    const endpoint = "https://web.push.apple.com/device-1"
    let current: object | null = null
    const subscription = {
      endpoint,
      toJSON: () => ({ endpoint, keys: { p256dh: "pk", auth: "au" } }),
      unsubscribe: async () => {
        current = null
        return true
      },
    }
    if (stub.subscribed) current = subscription
    const pushManager = {
      getSubscription: async () => current,
      subscribe: async () => {
        current = subscription
        return subscription
      },
    }
    const registration = { pushManager }
    Object.defineProperty(navigator, "serviceWorker", {
      value: { register: async () => registration, ready: Promise.resolve(registration) },
    })
    Object.defineProperty(window, "PushManager", { value: function PushManager() {} })
    let permission = stub.permission
    Object.defineProperty(window, "Notification", {
      value: {
        get permission() {
          return permission
        },
        requestPermission: async () => {
          permission = stub.answer ?? permission
          return permission
        },
      },
    })
  }, stub)
}

// Real shape of a working turn: a run of actions between two messages.
export const actionRun = [
  { kind: "user", text: "Rode os testes e corrija o que falhar.", at: ago(12), tool: null },
  ...[
    ["Bash", "Rodar a suíte de testes", "uv run pytest -q"],
    ["Read", "Lendo test_pagamento.py", "Read tests/test_pagamento.py"],
    ["Read", "Lendo pagamento.py", "Read src/webhooks/pagamento.py"],
    ["Grep", "Buscando no código", "Grep verify_signature"],
    ["Edit", "Editando pagamento.py", "Edit src/webhooks/pagamento.py"],
    ["Bash", "Rodar só os testes do webhook", "uv run pytest tests/test_pagamento.py -q"],
  ].flatMap(([tool, text, detail], i) => [
    { kind: "tool_use", text, at: ago(11 - i), tool, detail },
    { kind: "tool_result", text: "ok", at: ago(11 - i), tool: null },
  ]),
  { kind: "assistant", text: "O teste falhava por causa do fuso; corrigi e a suíte passou.", at: ago(4), tool: null },
]

// A message typed while the turn runs, not yet picked up by the CLI.
// A turn held by a shell command still running in the foreground.
export const queuedRun = [
  ...actionRun.slice(0, -1),
  { kind: "tool_use", text: "Rodar a suíte inteira", at: ago(1), tool: "Bash", detail: "uv run pytest" },
]
export const queuedSessions = sessions.map((s) =>
  s.id === "codex"
    ? {
        ...s,
        queue: [
          { id: "q-lint", text: "Depois disso, roda o lint também." },
          { id: "q-readme", text: "E atualiza o README com o comando novo de testes." },
        ],
      }
    : s,
)

const evidence = {
  media_type: "image/png",
  data: readFileSync(path.join(__dirname, "evidence.png")).toString("base64"),
}

// Commands Claude suggests in a code block: each block gets its own copy button.
export const codeRun = [
  { kind: "user", text: "Como eu rodo o script de novo?", at: ago(3), tool: null },
  {
    kind: "assistant",
    text: [
      "Liga a aplicação e roda:",
      "",
      "```",
      "sed -i 's/^APPLY = False/APPLY = True/' /tmp/fit/cancel_orphan_debits.py",
      "PYTHONPATH=src uv run python /tmp/fit/cancel_orphan_debits.py",
      "```",
      "",
      "Depois confere o log:",
      "",
      "```",
      "tail -f /tmp/fit/cancel.log",
      "```",
    ].join("\n"),
    at: ago(2),
    tool: null,
  },
]

// The CLI summed the conversation up when the context filled, then kept working.
export const summaryRun = [
  { kind: "user", text: "Corrige o reenvio de pagamentos que falha no webhook", at: ago(40), tool: null },
  {
    kind: "notice",
    text: "Conversa resumida para liberar espaço",
    at: ago(5),
    tool: null,
    detail: [
      "This session is being continued from a previous conversation that ran out of context.",
      "",
      "1. Primary Request: corrigir o reenvio de pagamentos quando o webhook responde 500.",
      "2. Done: teste que reproduz a falha em `tests/webhook/test_retry.py`.",
      "3. Next: aplicar o backoff e rodar a suíte do webhook.",
    ].join("\n"),
  },
  { kind: "assistant", text: "Aplicando o backoff no reenvio agora.", at: ago(4), tool: null },
]

// Files the person attached besides images: Claude reads them from where they were saved.
export const fileRun = [
  {
    kind: "user",
    text: "Confere se os pagamentos batem com a planilha",
    at: ago(9),
    tool: null,
    images: [evidence],
    files: [
      { name: "pagamentos-dezembro.xlsx", path: "/anexos/a/1/pagamentos-dezembro.xlsx" },
      { name: "contrato-de-prestacao-de-servicos-assinado-2026.pdf", path: "/anexos/a/2/contrato.pdf" },
    ],
  },
  { kind: "assistant", text: "Li as duas abas: 79 pagamentos, 3 sem pedido.", at: ago(8), tool: null },
  {
    kind: "user",
    text: "",
    at: ago(7),
    tool: null,
    files: [{ name: "pedidos.csv", path: "/anexos/a/3/pedidos.csv" }],
  },
]

// A page the session wrote: the cockpit opens it in a sandboxed drawer.
export const artifactPage =
  "<!doctype html><body style='font-family:sans-serif;margin:0;padding:24px;background:#0a0d12;color:#e6edf3'>" +
  "<h1>Prévia da identidade</h1><p>Marca, fontes e o celular mockado.</p></body>"
export const artifactRun = [
  { kind: "user", text: "Me mostra a prévia do visual", at: ago(5), tool: null },
  {
    kind: "tool_use",
    text: "Escrevendo index.html",
    at: ago(4),
    tool: "Write",
    detail: "Write /home/dev/cockpit/.previews/identidade/index.html",
  },
  { kind: "tool_result", text: "File created successfully", at: ago(4), tool: null },
  { kind: "assistant", text: "A prévia está pronta: abra pelo botão Ver.", at: ago(3), tool: null },
]

// A print the person attached, a screenshot a tool read, and a background task that ended.
export const imageRun = [
  { kind: "user", text: "Olha esse erro no CI", at: ago(9), tool: null, images: [evidence] },
  { kind: "assistant", text: "Vou rodar os testes e te mostrar a saída.", at: ago(8), tool: null },
  { kind: "tool_use", text: "Lendo evidence.png", at: ago(7), tool: "Read", detail: "Read /tmp/evidence.png" },
  { kind: "tool_result", text: "", at: ago(7), tool: null, images: [evidence] },
  { kind: "notice", text: "Tarefa em segundo plano terminou", at: ago(6), tool: null },
  {
    kind: "assistant",
    text: "A suíte passou: 50 testes, e o webhook responde assinatura válida.",
    at: ago(5),
    tool: null,
  },
]

const plan = `1. Ler o segredo de WEBHOOK_SECRET no settings, falhando na subida se faltar.
2. Em handle(), calcular o HMAC-SHA256 do corpo cru e comparar com hmac.compare_digest.
3. Responder 401 sem detalhe quando a assinatura não bater.
4. Testes: assinatura certa, errada, ausente e corpo alterado.
5. Rodar a suíte do módulo e o lint.

Fora: rotação do segredo e reenvio de eventos.`

export const planSession = session({
  id: "plano",
  title: "Assinatura do webhook",
  cwd: "/home/dev/work/loja-api",
  account: "work",
  status: "waiting",
  permission_mode: "plan",
  pending: { id: "p-plan", tool: "ExitPlanMode", summary: plan, dangerous: false, questions: [], rules: [] },
  waiting_since: ago(1),
})

export const planConversation = [
  ...conversation.slice(0, 4),
  { kind: "tool_use", text: "Plano pronto", at: ago(1), tool: "ExitPlanMode", detail: plan },
]

const storage = {
  question: "Onde guardar as sessões que o cockpit cria?",
  header: "Armazenamento",
  multi_select: false,
  options: [
    {
      label: "Arquivo JSON",
      description: "Um arquivo por conta, escrito de forma atômica. Simples e sem dependência.",
    },
    {
      label: "SQLite",
      description:
        "Um banco local com consultas e índices. Vale se o histórico crescer muito ou se precisar filtrar por data, conta e pasta ao mesmo tempo.",
    },
    { label: "Só em memória", description: "Some ao reiniciar o serviço." },
  ],
}

const ask = (id: string, title: string, questions: Fixture[]) =>
  session({
    id,
    title,
    cwd: "/home/dev/personal/cockpit",
    account: "personal",
    status: "waiting",
    pending: {
      id: `p-${id}`,
      tool: "AskUserQuestion",
      summary: questions[0].question,
      dangerous: false,
      questions,
      rules: [],
    },
    waiting_since: ago(2),
  })

export const askSession = ask("pergunta", "Guardar sessões", [storage])

export const askManySession = ask("perguntas", "Notificações no celular", [
  storage,
  {
    question: "Quais avisos devem chegar no celular?",
    header: "Avisos",
    multi_select: true,
    options: [
      { label: "Pedido de permissão", description: "Quando o Claude para esperando você." },
      { label: "Sessão caiu", description: "" },
      { label: "Turno terminou", description: "Só quando você não está com a tela aberta." },
    ],
  },
  {
    question: "Quanto tempo esperar antes de avisar?",
    header: "Espera",
    multi_select: false,
    options: [
      { label: "Na hora", description: "" },
      { label: "Depois de 1 minuto", description: "Evita aviso quando você já está olhando." },
    ],
  },
  {
    question: "Agrupar avisos da mesma sessão?",
    header: "",
    multi_select: false,
    options: [
      { label: "Sim", description: "Um aviso por sessão, o mais novo substitui o anterior." },
      { label: "Não", description: "" },
    ],
  },
])

export const manyRules = sessions.map((s) =>
  s.id === "webhook"
    ? {
        ...s,
        pending: {
          ...(s.pending as Fixture),
          rules: ["uv run pytest:*", "WebFetch(domain:docs.astral.sh)", "uv run ruff check:*"],
        },
      }
    : s,
)

export const longRule = sessions.map((s) =>
  s.id === "webhook"
    ? {
        ...s,
        pending: {
          ...(s.pending as Fixture),
          rules: ["docker compose -f infra/docker-compose.integration.yml run --rm api uv run pytest:*"],
        },
      }
    : s,
)
const later = (hours: number) => new Date(NOW.getTime() + hours * 60 * 60_000).toISOString()

export const usage = [
  { account: "personal", window: "five_hour", used_pct: 37, resets_at: later(2.5) },
  { account: "personal", window: "seven_day", used_pct: 55, resets_at: later(60) },
  { account: "work", window: "five_hour", used_pct: 86, resets_at: later(1) },
  { account: "work", window: "seven_day", used_pct: 97, resets_at: later(30) },
]

const file = (path: string, change: string, added: number | null, removed: number | null) => ({
  path,
  change,
  added,
  removed,
})

// Real volume: a feature branch mid-work, with a deep path that has to be cut and a binary file.
export const changes = {
  repo: true,
  branch: "feat/webhook-retry-com-backoff-exponencial",
  pr: { number: 142, url: "https://github.com/exemplo/loja-api/pull/142", state: "OPEN", checks: "pending" },
  files: [
    file("api/src/vitrine/channels/whatsapp/webhook_handler.py", "modified", 48, 12),
    file("api/src/vitrine/channels/whatsapp/retry_policy.py", "added", 96, 0),
    file("api/tests/channels/whatsapp/test_webhook_handler.py", "modified", 120, 8),
    file("api/tests/channels/whatsapp/test_retry_policy.py", "added", 74, 0),
    file("api/src/vitrine/core/models.py", "modified", 6, 1),
    file("api/src/vitrine/legacy/old_retry.py", "deleted", 0, 58),
    file("web/src/components/settings/webhook-retry-settings-panel.tsx", "modified", 31, 17),
    file("web/public/retry-diagram.png", "modified", null, null),
    file("docs/adrs/0012-retry-com-backoff.md", "untracked", null, null),
    file("scripts/replay_failed_webhooks.py", "untracked", null, null),
  ],
}

// The disk the folder picker browses: /home is the top, as the home folder is for the API.
export const folderTree: Record<string, string[]> = {
  "/home": ["dev", "Documentos", "Downloads"],
  "/home/dev": ["agenda", "catalogo", "cockpit", "templates", "tradutor", "uptime", "vitrine", "work"],
  "/home/dev/work": ["loja-api", "loja-bot", "site-institucional", "relatorios-de-vendas-consolidados-2026"],
  "/home/dev/templates": [],
}

// Real volume for the archive: a handful of finished sessions out of the way.
export const withArchived = [
  ...sessions,
  ...["Migração do banco de pagamentos", "Spike de OCR nas notas", "Relatório de vendas"].map((title, i) => ({
    ...sessions.find((s) => s.id === "gree"),
    id: `arq-${i}`,
    title,
    archived: true,
  })),
]

// A running session with no output for 23 minutes: probably stuck.
export const withStalled = sessions.map((s) => (s.id === "pr" ? { ...s, updated_at: ago(23) } : s))

export const quoteRun = [
  ...imageRun,
  {
    kind: "user",
    text: "> A suíte passou: 50 testes, e o webhook responde assinatura válida.\n\nRoda também os de pagamento antes do PR",
    at: ago(4),
    tool: null,
  },
  { kind: "assistant", text: "Rodei: os 12 de pagamento passam. Abro o PR?", at: ago(3), tool: null },
]

const commandAt = (minutes: number) => ago(minutes)
export const commandRun = [
  ...quoteRun,
  {
    kind: "command",
    text: "npm test -- --reporter=dot",
    detail:
      "> web@0.1.0 test\n> vitest run --reporter=dot\n\n··························\n\n Test Files  12 passed (12)\n      Tests  148 passed (148)\n   Duration  4.21s\n",
    at: commandAt(2),
    tool: null,
    run: { id: "r0", running: false, exit_code: 0, stopped: false },
  },
  {
    kind: "command",
    text: "git push origin feat/webhook-pagamento",
    detail:
      "error: failed to push some refs to 'github.com:acme/loja-api.git'\nhint: Updates were rejected because the remote contains work that you do not\nhint: have locally.\n",
    at: commandAt(1.5),
    tool: null,
    run: { id: "r1", running: false, exit_code: 1, stopped: false },
  },
  {
    kind: "command",
    text: "npm run dev",
    detail:
      "> web@0.1.0 dev\n> next dev --port 3456\n\n   ▲ Next.js 16.5.0\n   - Local:        http://localhost:3456\n\n ✓ Ready in 1.8s\n GET /sessoes/evals 200 in 412ms\n",
    at: commandAt(1),
    tool: null,
    run: { id: "r2", running: true, exit_code: null, stopped: false },
  },
]

// Read and idle, while the suite it started still runs in the background.
export const backgroundSessions = sessions.map((s) =>
  s.id === "lida"
    ? {
        ...s,
        handoff: null,
        last_activity: "A suíte está rodando. Aviso quando terminar.",
        tasks: [{ id: "t-suite", kind: "shell", description: "Roda a suíte inteira", started_at: ago(4) }],
      }
    : s,
)

// Two commands at once, the second one done first: the first still runs.
export const parallelRun = [
  { kind: "user", text: "Mede as vozes e olha o log", at: ago(10), tool: null },
  {
    kind: "tool_use",
    text: "Medir as vozes",
    at: ago(9.5),
    tool: "Bash",
    tool_use_id: "t1",
    detail: "python drift.py",
  },
  { kind: "tool_use", text: "Olhar o log", at: ago(9.4), tool: "Bash", tool_use_id: "t2", detail: "tail voz.log" },
  { kind: "tool_result", text: "log sem erro", at: ago(9.3), tool: null, tool_use_id: "t2" },
]

// The live stream under the test's control: each call delivers one event to the page.
export async function liveStream(page: Page) {
  await page.addInitScript(() => {
    class Stream extends EventTarget {
      static CLOSED = 2
      readyState = 1
      onopen?: () => void
      onmessage?: (event: MessageEvent) => void
      constructor() {
        super()
        setTimeout(() => {
          this.onopen?.()
          // Reachable only once open, as the server can only write then.
          Object.assign(window, { stream: this })
        })
      }
      close() {}
    }
    Object.assign(window, { EventSource: Stream })
  })
  const deliver = async (type: string, data: unknown) => {
    await page.waitForFunction(() => "stream" in window)
    await page.evaluate(
      ([type, data]) => {
        const stream = (window as unknown as { stream: EventTarget & { onmessage?: (e: MessageEvent) => void } }).stream
        const event = new MessageEvent(type, { data })
        if (type === "message") stream.onmessage?.(event)
        else stream.dispatchEvent(event)
      },
      [type, JSON.stringify(data)] as const,
    )
  }
  return {
    text: (text: string, start = false) => deliver("text", { session_id: "codex", text, start }),
    entry: (entry: Fixture) =>
      deliver("message", {
        session: sessions.find((s) => s.id === "codex"),
        entry: { tool: null, at: ago(0), ...entry },
      }),
  }
}

// Agents are the user's own programs read from ~/.config/agents; these are made up, like every fixture here.
const minutesAgo = (minutes: number) => new Date(NOW.getTime() - minutes * 60_000).toISOString()

export const vigia = {
  id: "vigia",
  name: "Vigia",
  description: "Vigia a caixa de entrada e avisa no Telegram.",
  status: "ok",
  last_run: minutesAgo(8),
  failing_since: null,
  interval_minutes: 15,
  alerts_today: 0,
  seen_today: 32,
  has_settings: true,
}

const vigiaRules = `## #pagamentos
Avisa quando alguém pedir aprovação ou houver incidente.

## #pix-auto
Avisa só quando o relatório disser que tem problema. Ignora "tudo ok". Não repete o mesmo problema.`

const vigiaRulesFields = {
  rules: vigiaRules,
  rules_hint: "Uma regra por linha: o que precisa de você e o que pode esperar.",
  rules_unreadable: false,
}

export const vigiaQuiet = { ...vigia, alerts: [], ...vigiaRulesFields }

export const vigiaBusy = {
  ...vigia,
  alerts_today: 3,
  seen_today: 41,
  ...vigiaRulesFields,
  alerts: [
    {
      sent_at: minutesAgo(12),
      author: "Bot de monitoramento",
      place: "#pix-auto",
      link: "https://acme.slack.com/archives/C01PIX/p1765029000000100",
      summary: "relatório do pix automático aponta falha na conciliação de hoje",
      category: "incident",
    },
    {
      sent_at: minutesAgo(95),
      author: "Ana Souza",
      place: "#pagamentos",
      link: "https://acme.slack.com/archives/C01PAG/p1765023000000100",
      summary: "pede revisão do PR do repasse até as 17h",
      category: "needs_you",
    },
    {
      sent_at: minutesAgo(160),
      author: "Rafael Lima",
      place: "DM",
      link: "https://acme.slack.com/archives/D01RAF/p1765019000000100",
      summary: "pergunta se o deploy da conciliação sai hoje",
      category: "needs_you",
    },
  ],
}

export const vigiaWeek = {
  ...vigiaBusy,
  alerts: [
    ...vigiaBusy.alerts,
    {
      sent_at: minutesAgo(26 * 60),
      author: "Bot de monitoramento",
      place: "#pix-auto",
      link: "https://acme.slack.com/archives/C01PIX/p1764940000000100",
      summary: "relatório do pix automático com cobranças duplicadas",
      category: "incident",
    },
    {
      sent_at: minutesAgo(3 * 24 * 60 + 40),
      author: "Carla Dias",
      place: "#suporte",
      link: "https://acme.slack.com/archives/C01SUP/p1764770000000100",
      summary: "pede ajuda com o erro de login do síndico",
      category: "needs_you",
    },
  ],
}

export const vigiaFailing = { ...vigiaBusy, status: "failing", failing_since: minutesAgo(160) }
export const vigiaStopped = { ...vigiaQuiet, status: "stopped", last_run: minutesAgo(190), seen_today: 12 }

// A made-up agent's settings form, one field of each type, as an agent would declare it.
export const vigiaSettings = {
  unreadable: false,
  sections: [
    {
      key: "quando",
      title: "Quando roda",
      help: "Vale para todas as fontes.",
      fields: [
        { key: "dias", label: "Dias em que roda", type: "weekdays", help: "Nenhum marcado = todos os dias." },
        { key: "horario", label: "Horário em que roda", type: "time_window", optional: true },
        { key: "limite", label: "Avisos por rodada", type: "number", min: 1, max: 20 },
      ],
    },
    {
      key: "email",
      title: "E-mail",
      source: true,
      fields: [
        {
          key: "pastas",
          label: "Pastas",
          type: "multi",
          options: [
            { value: "entrada", label: "Entrada" },
            { value: "importantes", label: "Importantes" },
            { value: "enviados", label: "Enviados" },
          ],
        },
        { key: "resumo", label: "Resumo do dia às 18h", type: "toggle" },
        {
          key: "tom",
          label: "Tom do aviso",
          type: "choice",
          options: [
            { value: "curto", label: "Curto" },
            { value: "detalhado", label: "Detalhado" },
          ],
        },
        {
          key: "filtros",
          label: "Filtros",
          type: "list",
          help: "Cada filtro diz de quem e o que precisa de você.",
          item: [
            { key: "nome", label: "Nome do filtro", type: "text" },
            { key: "remetentes", label: "Só destes remetentes", type: "tags", optional: true },
            { key: "regra", label: "O que avisa", type: "longtext" },
          ],
        },
      ],
    },
  ],
  values: {
    quando: { dias: ["mon", "tue", "wed", "thu", "fri"], horario: { start: "08:00", end: "19:00" }, limite: 5 },
    email: {
      enabled: true,
      pastas: ["entrada", "importantes"],
      resumo: false,
      tom: "curto",
      filtros: [
        { nome: "Financeiro", remetentes: ["boletos@banco.exemplo"], regra: "Avisa se vencer hoje." },
        { nome: "Clientes", remetentes: [], regra: "Avisa quando pedirem retorno." },
      ],
    },
  },
}
