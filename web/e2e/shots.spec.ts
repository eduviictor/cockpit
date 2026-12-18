import { type Page, test } from "@playwright/test"

import {
  backgroundSessions,
  vigia,
  vigiaBusy,
  vigiaFailing,
  vigiaQuiet,
  vigiaStopped,
  vigiaSettings,
  vigiaWeek,
  codeRun,
  summaryRun,
  fileRun,
  artifactRun,
  actionRun,
  askManySession,
  askSession,
  fullBoard,
  imageRun,
  quoteRun,
  commandRun,
  liveStream,
  longConversation,
  longRule,
  manyRules,
  mockApi,
  parallelRun,
  planConversation,
  planSession,
  queuedRun,
  queuedSessions,
  sessions,
  stubPush,
  changes,
  usage,
  versions,
  withArchived,
  withStalled,
} from "./fixtures"

const withContext = (percent: number) =>
  sessions.map((s) => (s.id === "webhook" ? { ...s, context_percent: percent } : s))

const autoSessions = sessions.map((s) => (s.id === "evals" ? { ...s, permission_mode: "auto", model: "opus" } : s))

// Visual review, not a test: `npm run shots` writes .shots/<name>-<width>-<theme>.png for a person or an
// agent to look at against the rubric in DESIGN.md. Each capture is one viewport, never the full page.
const views = [
  { name: "agentes", route: "/agentes", list: sessions, agents: [vigia] },
  { name: "agente-vazio", route: "/agentes/vigia", list: sessions, agents: [vigia], agent: vigiaQuiet },
  { name: "agente-avisos", route: "/agentes/vigia", list: sessions, agents: [vigiaBusy], agent: vigiaBusy },
  {
    name: "agente-falhando",
    route: "/agentes/vigia",
    list: sessions,
    agents: [vigiaFailing],
    agent: vigiaFailing,
  },
  { name: "agente-parado", route: "/agentes/vigia", list: sessions, agents: [vigiaStopped], agent: vigiaStopped },
  {
    name: "agente-lista-avisos",
    route: "/agentes/vigia/avisos",
    list: sessions,
    agents: [vigiaBusy],
    agent: vigiaBusy,
  },
  {
    name: "agente-lista-7dias",
    route: "/agentes/vigia/avisos?dias=7",
    list: sessions,
    agents: [vigiaBusy],
    agent: vigiaWeek,
  },
  { name: "agente-regras", route: "/agentes/vigia/regras", list: sessions, agents: [vigiaBusy], agent: vigiaBusy },
  {
    name: "agente-config",
    route: "/agentes/vigia/configuracoes",
    list: sessions,
    agents: [vigiaBusy],
    agent: vigiaBusy,
    settings: vigiaSettings,
  },
  {
    name: "agente-config-fim",
    route: "/agentes/vigia/configuracoes",
    list: sessions,
    agents: [vigiaBusy],
    agent: vigiaBusy,
    settings: vigiaSettings,
    clicks: ["sáb"],
    scroll: 4000,
  },
  { name: "painel-com-agentes", route: "/", list: sessions, agents: [vigiaBusy] },
  { name: "agente-erro", route: "/agentes/vigia", list: sessions, agents: [vigia], agent: "error" as const },
  { name: "agente-inexistente", route: "/agentes/outro", list: sessions, agents: [vigia], agent: "missing" as const },
  { name: "ajustes-agentes", route: "/ajustes", list: sessions, agents: [vigiaBusy] },
  { name: "painel", route: "/", list: sessions },
  { name: "painel-uso", route: "/", list: sessions, usage },
  { name: "painel-uso-uma-conta", route: "/", list: sessions, usage: usage.slice(0, 2) },
  { name: "conversa", route: "/sessoes/webhook", list: sessions },
  { name: "conversa-longa", route: "/sessoes/evals", list: sessions, conversation: longConversation },
  { name: "conversa-perigo", route: "/sessoes/bot", list: sessions },
  { name: "conversa-pausada", route: "/sessoes/gree", list: sessions },
  { name: "conversa-rodando", route: "/sessoes/codex", list: sessions },
  { name: "conversa-paralelas", route: "/sessoes/codex", list: sessions, conversation: parallelRun },
  {
    name: "conversa-escrevendo",
    route: "/sessoes/codex",
    list: sessions,
    conversation: actionRun.slice(0, -1),
    writing: "O teste falhava por causa do **fuso**:\n\n- o servidor grava em UTC;\n- o teste compar",
  },
  { name: "conversa-fila", route: "/sessoes/codex", list: queuedSessions, conversation: queuedRun },
  { name: "conversa-abrir-pr", route: "/sessoes/evals", list: sessions },
  { name: "conversa-abrir-vscode", route: "/sessoes/evals", list: sessions, changes: { ...changes, pr: null } },
  { name: "conversa-opcoes", route: "/sessoes/codex", list: sessions, clicks: ["Mais opções"] },
  { name: "conversa-imagens", route: "/sessoes/evals", list: sessions, conversation: imageRun },
  {
    name: "conversa-imagem-ampliada",
    route: "/sessoes/evals",
    list: sessions,
    conversation: imageRun,
    clicks: ["Ampliar imagem 1"],
  },
  { name: "conversa-citar", route: "/sessoes/evals", list: sessions, conversation: quoteRun, select: "A suíte passou" },
  {
    name: "conversa-citacao",
    route: "/sessoes/evals",
    list: sessions,
    conversation: quoteRun,
    select: "A suíte passou",
    clicks: ["Citar trecho"],
    type: "E o de pagamento?",
  },
  { name: "conversa-execucoes", route: "/sessoes/evals", list: sessions, conversation: commandRun },
  { name: "conversa-execucao-digitando", route: "/sessoes/evals", list: sessions, type: "!npm test" },
  { name: "conversa-raio", route: "/sessoes/codex", list: sessions, type: "Para, usa o outro arquivo" },
  { name: "conversa-acoes", route: "/sessoes/evals", list: sessions, conversation: actionRun },
  {
    name: "conversa-acoes-abertas",
    route: "/sessoes/evals",
    list: sessions,
    conversation: actionRun,
    expand: "6 ações",
  },
  { name: "conversa-detalhe", route: "/sessoes/codex", list: sessions, expand: "Ver o que mudou no handler" },
  { name: "conversa-anexo", route: "/sessoes/evals", list: sessions, attach: true },
  { name: "conversa-resumo", route: "/sessoes/evals", list: sessions, conversation: summaryRun },
  {
    name: "conversa-resumo-aberto",
    route: "/sessoes/evals",
    list: sessions,
    conversation: summaryRun,
    expand: "Conversa resumida para liberar espaço",
  },
  { name: "painel-segundo-plano", route: "/", list: backgroundSessions },
  { name: "conversa-codigo", route: "/sessoes/evals", list: sessions, conversation: codeRun },
  { name: "conversa-arquivos", route: "/sessoes/evals", list: sessions, conversation: fileRun },
  { name: "conversa-artefato", route: "/sessoes/evals", list: sessions, conversation: artifactRun, clicks: ["Ver"] },
  { name: "conversa-soltar", route: "/sessoes/evals", list: sessions, drag: true },
  { name: "conversa-modo", route: "/sessoes/evals", list: sessions, expand: "Modo: Pedir permissão" },
  { name: "conversa-auto", route: "/sessoes/evals", list: autoSessions },
  { name: "conversa-esforco", route: "/sessoes/evals", list: sessions, expand: "Esforço: Padrão" },
  {
    name: "conversa-comandos-menu",
    route: "/sessoes/evals",
    list: sessions.map((s) => (s.id === "evals" ? { ...s, context_percent: 62 } : s)),
    expand: "Comandos",
  },
  { name: "conversa-comandos", route: "/sessoes/evals", list: sessions, type: "/" },
  { name: "conversa-comandos-filtro", route: "/sessoes/evals", list: sessions, type: "/rev" },
  { name: "conversa-plano", route: "/sessoes/plano", list: [...sessions, planSession], conversation: planConversation },
  { name: "conversa-pergunta", route: "/sessoes/pergunta", list: [...sessions, askSession] },
  {
    name: "conversa-pergunta-outra",
    route: "/sessoes/pergunta",
    list: [...sessions, askSession],
    expand: "Outra resposta",
  },
  { name: "conversa-perguntas", route: "/sessoes/perguntas", list: [...sessions, askManySession] },
  {
    name: "conversa-perguntas-varias",
    route: "/sessoes/perguntas",
    list: [...sessions, askManySession],
    expand: "Arquivo JSON",
    check: ["Pedido de permissão", "Sessão caiu"],
  },
  { name: "painel-perguntas", route: "/", list: [askSession, askManySession, ...sessions] },
  { name: "conversa-contexto-0", route: "/sessoes/webhook", list: withContext(0) },
  { name: "conversa-contexto-62", route: "/sessoes/webhook", list: withContext(62) },
  { name: "conversa-contexto-75", route: "/sessoes/webhook", list: withContext(75) },
  { name: "conversa-contexto-90", route: "/sessoes/webhook", list: withContext(90) },
  {
    name: "conversa-compactar",
    route: "/sessoes/evals",
    list: sessions.map((s) => ({ ...s, context_percent: 91 })),
    clicks: ["O que isso quer dizer"],
  },
  { name: "conversa-sempre-varias", route: "/sessoes/webhook", list: manyRules },
  { name: "conversa-sempre-longa", route: "/sessoes/webhook", list: longRule },
  {
    name: "painel-sempre-varias",
    route: "/",
    list: [...manyRules.filter((s) => s.id === "webhook"), ...manyRules.filter((s) => s.id !== "webhook")],
  },
  {
    name: "mcps",
    route: "/sessoes/evals",
    list: sessions,
    expand: "Comandos",
    menuitem: "Ver MCPs Estado de cada servidor",
  },
  {
    name: "reiniciar-confirma",
    route: "/sessoes/codex",
    list: sessions,
    expand: "Comandos",
    menuitem: "Reiniciar sessão Recarrega os MCPs; a conversa continua",
  },
  { name: "mudancas", route: "/sessoes/webhook", list: sessions, clicks: ["Mais ações"], menuitem: "Ver mudanças" },
  {
    name: "mudancas-ci-falhou",
    route: "/sessoes/webhook",
    list: sessions,
    clicks: ["Mais ações"],
    menuitem: "Ver mudanças",
    changes: { ...changes, pr: { ...changes.pr, checks: "fail" } },
  },
  {
    name: "mudancas-ci-passou",
    route: "/sessoes/webhook",
    list: sessions,
    clicks: ["Mais ações"],
    menuitem: "Ver mudanças",
    changes: { ...changes, pr: { ...changes.pr, checks: "pass" } },
  },
  {
    name: "mudancas-vazio",
    route: "/sessoes/webhook",
    list: sessions,
    clicks: ["Mais ações"],
    menuitem: "Ver mudanças",
    changes: { repo: true, branch: "main", files: [], pr: null },
  },
  {
    name: "mudancas-sem-git",
    route: "/sessoes/webhook",
    list: sessions,
    clicks: ["Mais ações"],
    menuitem: "Ver mudanças",
    changes: { repo: false, branch: null, files: [], pr: null },
  },
  {
    name: "mudancas-erro",
    route: "/sessoes/webhook",
    list: sessions,
    clicks: ["Mais ações"],
    menuitem: "Ver mudanças",
    changes: "error" as const,
  },
  { name: "conversa-menu", route: "/sessoes/webhook", list: sessions, clicks: ["Mais ações"] },
  {
    name: "conversa-renomear",
    route: "/sessoes/webhook",
    list: sessions,
    clicks: ["Mais ações"],
    menuitem: "Renomear",
  },
  { name: "conversa-arquivada", route: "/sessoes/arq-0", list: withArchived },
  { name: "conversa-arquivada-menu", route: "/sessoes/arq-0", list: withArchived, clicks: ["Mais ações"] },
  {
    name: "conversa-arquivar-aviso",
    route: "/sessoes/webhook",
    list: sessions,
    clicks: ["Mais ações"],
    menuitem: "Arquivar",
  },
  { name: "painel-arquivadas", route: "/", list: withArchived },
  { name: "painel-arquivadas-abertas", route: "/", list: withArchived, clicks: ["Arquivadas (3)"], scroll: 500 },
  { name: "conversa-pedidos", route: "/sessoes/evals", list: sessions },
  { name: "painel-travada", route: "/", list: withStalled, reveal: "Abrir conversa: Revisar PR #412" },
  { name: "painel-busca", route: "/", list: withArchived, search: "pagamentos" },
  { name: "painel-busca-arquivadas", route: "/", list: withArchived, search: "agenda" },
  { name: "painel-busca-vazia", route: "/", list: withArchived, search: "kubernetes" },
  { name: "menu-busca", route: "/", list: withArchived, menu: true, sideSearch: "pagamentos" },
  { name: "sessoes", route: "/sessoes", list: sessions },
  { name: "sessoes-esperando", route: "/sessoes", list: sessions, clicks: ["Esperando"] },
  { name: "sessoes-vazia", route: "/sessoes", list: [] },
  { name: "uso", route: "/uso", list: sessions, usage },
  { name: "ajustes", route: "/ajustes", list: sessions, version: versions.nova },
  { name: "nova-sessao", route: "/", list: fullBoard, clicks: ["Nova sessão"] },
  { name: "nova-sessao-procurar", route: "/", list: fullBoard, clicks: ["Nova sessão", "Procurar outra pasta"] },
  { name: "nova-sessao-escolhida", route: "/", list: fullBoard, clicks: ["Nova sessão"], pick: "vitrine" },
  {
    name: "nova-sessao-isolada",
    route: "/",
    list: fullBoard,
    clicks: ["Nova sessão"],
    pick: "vitrine",
    isolated: true,
  },
  { name: "nova-sessao-primeira", route: "/", list: [], clicks: ["Nova sessão"] },
  { name: "nova-sessao-anexos", route: "/", list: fullBoard, clicks: ["Nova sessão"], dialogAttach: true },
  {
    name: "nova-sessao-texto-longo",
    route: "/",
    list: fullBoard,
    clicks: ["Nova sessão"],
    prompt: "Uma linha longa sobre o que a sessão deve fazer primeiro.\n".repeat(30),
  },
  { name: "conversa-caiu", route: "/sessoes/deploy", list: sessions },
  { name: "conversa-vazia", route: "/sessoes/evals", list: sessions, conversation: [] },
  { name: "notif-desligada", route: "/", list: sessions, menu: true, push: { permission: "default" as const } },
  {
    name: "notif-ligada",
    route: "/",
    list: sessions,
    menu: true,
    push: { permission: "granted" as const, subscribed: true },
  },
  { name: "notif-bloqueada", route: "/", list: sessions, menu: true, push: { permission: "denied" as const } },
  { name: "notif-instalar", route: "/", list: sessions, menu: true, push: "install" as const },
  { name: "versao-atualizado", route: "/", list: sessions, version: versions.atualizado, menu: true },
  { name: "versao-nova", route: "/", list: sessions, version: versions.nova, menu: true },
  { name: "versao-atualizando", route: "/", list: sessions, version: versions.atualizando, menu: true },
  { name: "versao-confirmar", route: "/", list: sessions, version: versions.nova, menu: true, expand: "Atualizar" },
  { name: "versao-falhou", route: "/", list: sessions, version: versions.falhou, menu: true },
  { name: "conversa-carregando", route: "/sessoes/evals", list: sessions, conversation: "hang" as const },
  { name: "vazio", route: "/", list: [] },
  { name: "cheio", route: "/", list: fullBoard },
  { name: "cheio-pasta-aberta", route: "/", list: fullBoard, pick: "dev" },
]
const widths = [390, 768, 1440]

for (const width of widths)
  test.describe(`${width}`, () => {
    // The phone width is shot as a phone: touch screen, so the finger-sized targets apply.
    if (width === 390) test.use({ hasTouch: true, isMobile: true })
    shoot(width)
  })

function shoot(width: number) {
  for (const view of views) {
    for (const scheme of ["light", "dark"] as const) {
      const name = `${view.name}-${width}-${scheme}`
      test(`${name} @shots`, async ({ page }) => {
        if ("push" in view && view.push === "install")
          await page.addInitScript(() => {
            Object.defineProperty(navigator, "userAgent", { value: "Mozilla/5.0 (iPhone; CPU iPhone OS 18_0)" })
            // @ts-expect-error -- Safari outside the Home Screen app has no PushManager
            delete window.PushManager
          })
        else if ("push" in view && view.push) await stubPush(page, view.push)
        const stream = "writing" in view ? await liveStream(page) : null
        await mockApi(page, {
          pushKey: "push" in view ? "BKEY" : undefined,
          list: view.list,
          conversation: "conversation" in view ? view.conversation : undefined,
          version: "version" in view ? view.version : undefined,
          usage: "usage" in view ? view.usage : undefined,
          changes: "changes" in view ? view.changes : undefined,
          agents: "agents" in view ? view.agents : undefined,
          agent: "agent" in view ? view.agent : undefined,
          settings: "settings" in view ? view.settings : undefined,
        })
        await page.setViewportSize({ width, height: 900 })
        await page.emulateMedia({ colorScheme: scheme, reducedMotion: "reduce" })
        // The phone has no side menu: what lived in it is the Sessões and Ajustes screens.
        const phoneMenu = "menu" in view && width < 768
        await page.goto(phoneMenu ? ("sideSearch" in view ? "/sessoes" : "/ajustes") : view.route)
        if (stream && "writing" in view) await stream.text(view.writing ?? "", true)
        // On the phone the session menu holds the mode, model and effort.
        const inMenu = width < 768 && "expand" in view && /^(Modo|Modelo|Esforço)/.test(view.expand ?? "")
        if (inMenu) await page.getByRole("button", { name: /^Mais ações/ }).click()
        else if ("expand" in view && /^(Modo|Modelo|Esforço|Comandos)/.test(view.expand ?? ""))
          await page.getByRole("button", { name: /^Mais opções/ }).click()
        if ("expand" in view && !inMenu)
          await page
            .getByRole("button", { name: view.expand })
            .or(page.getByRole("radio", { name: view.expand }))
            .click()
        if ("select" in view && view.select)
          await page
            .getByText(view.select)
            .first()
            .evaluate((node) => {
              const range = document.createRange()
              range.selectNodeContents(node)
              document.getSelection()?.removeAllRanges()
              document.getSelection()?.addRange(range)
            })
        if ("clicks" in view)
          for (const name of view.clicks ?? []) await page.getByRole("button", { name, exact: true }).last().click()
        if ("menuitem" in view && view.menuitem) {
          const item = page.getByRole("menuitem", { name: view.menuitem })
          // The phone menu is a bottom sheet of buttons.
          await item.or(page.getByRole("dialog").getByRole("button", { name: view.menuitem })).click()
        }
        if ("scroll" in view && view.scroll) await page.mouse.wheel(0, view.scroll)
        if ("pick" in view && view.pick) await page.getByRole("button", { name: new RegExp(`^${view.pick} `) }).click()
        if ("isolated" in view) await page.getByText("Cópia isolada").click()
        if ("reveal" in view && view.reveal)
          await page.getByRole("button", { name: view.reveal }).scrollIntoViewIfNeeded()
        if ("search" in view && view.search)
          await page.getByRole("searchbox", { name: "Buscar sessões" }).fill(view.search)
        if ("sideSearch" in view && view.sideSearch)
          await page
            .getByRole("searchbox", { name: phoneMenu ? "Buscar sessões" : "Buscar sessão" })
            .fill(view.sideSearch)
        if ("check" in view)
          for (const name of view.check ?? []) await page.getByRole("checkbox", { name: new RegExp(name) }).click()
        if ("type" in view && view.type) await page.getByRole("textbox", { name: "Mensagem" }).fill(view.type)
        if ("attach" in view) await page.getByTestId("file-picker").setInputFiles(await attachments(page))
        if ("prompt" in view && view.prompt) await page.getByLabel("Primeira mensagem").fill(view.prompt)
        if ("dialogAttach" in view)
          await page.getByTestId("new-session-file-picker").setInputFiles(await attachments(page))
        if ("drag" in view)
          await page.getByRole("textbox", { name: "Mensagem" }).dispatchEvent("dragover", {
            dataTransfer: await page.evaluateHandle(() => {
              const transfer = new DataTransfer()
              transfer.items.add(new File(["x"], "nota.pdf", { type: "application/pdf" }))
              return transfer
            }),
          })
        // a route the dev server compiles on first visit can still be fetching after the fixed pause
        await page.waitForLoadState("networkidle")
        await page.waitForTimeout(400)
        await page.screenshot({ path: `.shots/${name}.png` })
      })
    }
  }
}

// Two images and three files, one with a name too long to fit: the mix the composer must hold.
async function attachments(page: Page) {
  const shot = await page.screenshot()
  const text = (size: number) => Buffer.alloc(size, "a")
  return [
    { name: "print.png", mimeType: "image/png", buffer: shot },
    { name: "erro-ci.png", mimeType: "image/png", buffer: shot },
    { name: "pagamentos-dezembro.xlsx", mimeType: "application/octet-stream", buffer: text(2_400_000) },
    { name: "contrato-de-prestacao-de-servicos-assinado-2026.pdf", mimeType: "application/pdf", buffer: text(830_000) },
    { name: "pedidos.csv", mimeType: "text/csv", buffer: text(12_000) },
  ]
}
