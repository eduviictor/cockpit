import { expect, type Page, test } from "@playwright/test"

import {
  actionRun,
  vigiaBusy,
  vigiaSettings,
  artifactRun,
  backgroundSessions,
  codeRun,
  summaryRun,
  fileRun,
  changes,
  fullBoard,
  imageRun,
  longConversation,
  quoteRun,
  mockApi,
  NOW,
  askManySession,
  askSession,
  planConversation,
  usage,
  planSession,
  queuedRun,
  queuedSessions,
  withArchived,
  withStalled,
  sessions,
  stubPush,
  versions,
} from "./fixtures"

function collectErrors(page: Page) {
  const errors: string[] = []
  page.on("pageerror", (error) => errors.push(error.message))
  page.on("console", (message) => {
    if (message.type() === "error" && !message.text().includes("502")) errors.push(message.text())
  })
  return errors
}

// Mode, model, effort, commands and attach sit behind the composer's "+".
async function openMore(page: Page) {
  const toggle = page.getByRole("button", { name: /^(Mais|Fechar) opções/ })
  if ((await toggle.getAttribute("aria-expanded")) !== "true") await toggle.click()
}

test.describe("telas da barra de abas", () => {
  for (const [route, title] of [
    ["/sessoes", "Sessões"],
    ["/uso", "Uso"],
    ["/ajustes", "Ajustes"],
  ])
    test(`should render ${route} without errors in both themes`, async ({ page }) => {
      const errors = collectErrors(page)
      await mockApi(page, { usage })
      for (const scheme of ["light", "dark"] as const) {
        await page.emulateMedia({ colorScheme: scheme })
        await page.goto(route)
        await expect(page.getByRole("heading", { level: 1, name: title })).toBeVisible()
      }
      expect(errors).toEqual([])
    })
})

test.describe("agentes", () => {
  test("should render the list and the agent page without errors in both themes", async ({ page }) => {
    const errors = collectErrors(page)
    await mockApi(page, { agents: [vigiaBusy], agent: vigiaBusy })
    for (const scheme of ["light", "dark"] as const) {
      await page.emulateMedia({ colorScheme: scheme })
      await page.goto("/agentes")
      await expect(page.getByRole("heading", { level: 1, name: "Agentes" })).toBeVisible()
      await page.goto("/agentes/vigia")
      await expect(page.getByRole("heading", { level: 1, name: "Vigia" })).toBeVisible()
      await expect(page.getByRole("link", { name: /pede revisão do PR do repasse/ })).toHaveAttribute(
        "href",
        /^https:\/\//,
      )
    }
    expect(errors).toEqual([])
  })

  test("should draw the declared settings and save what changed", async ({ page }) => {
    const api = await mockApi(page, { agents: [vigiaBusy], agent: vigiaBusy, settings: vigiaSettings })
    await page.goto("/agentes/vigia/configuracoes")
    const save = page.getByRole("button", { name: "Salvar configurações" })
    await expect(save).toBeDisabled()
    await page.getByRole("button", { name: "sáb" }).click()
    await page.getByRole("button", { name: "Enviados" }).click()
    await page.getByRole("button", { name: "Adicionar", exact: true }).last().click()
    await save.click()
    await expect(page.getByText("Configurações salvas")).toBeVisible()
    const body = api.posts.find((p) => p.url === "/api/agents/vigia/settings")?.body as {
      values: { quando: { dias: string[] }; email: { pastas: string[]; filtros: unknown[] } }
    }
    expect(body.values.quando.dias).toContain("sat")
    expect(body.values.email.pastas).toEqual(["entrada", "importantes", "enviados"])
    expect(body.values.email.filtros).toHaveLength(3)
  })

  test("should hide the settings page for an agent without a form", async ({ page }) => {
    const plain = { ...vigiaBusy, has_settings: false }
    await mockApi(page, { agents: [plain], agent: plain })
    await page.goto("/agentes/vigia")
    await expect(page.getByRole("link", { name: "Configurações" })).toHaveCount(0)
  })

  test("should save the rules and keep the button off until the text changes", async ({ page }) => {
    const api = await mockApi(page, { agents: [vigiaBusy], agent: vigiaBusy })
    await page.goto("/agentes/vigia/regras")
    const save = page.getByRole("button", { name: "Salvar regras" })
    await expect(save).toBeDisabled()
    await page.getByRole("textbox", { name: "Regras" }).fill("## #suporte\nAvisa quando citarem o repasse.")
    await save.click()
    await expect(page.getByText("Regras salvas")).toBeVisible()
    await expect(save).toBeDisabled()
    expect(api.posts).toContainEqual({
      url: "/api/agents/vigia/rules",
      body: { text: "## #suporte\nAvisa quando citarem o repasse." },
    })
  })
})

test.describe("painel", () => {
  test("should render without errors in both themes", async ({ page }) => {
    const errors = collectErrors(page)
    await mockApi(page)
    for (const scheme of ["light", "dark"] as const) {
      await page.emulateMedia({ colorScheme: scheme })
      await page.goto("/")
      await expect(page.getByRole("heading", { level: 1, name: "Painel" })).toBeVisible()
      await expect(page.getByRole("region", { name: "Resumo" })).toContainText("5")
    }
    expect(errors).toEqual([])
  })

  test("should show how the last turn closed on the card and in the menu", async ({ page }) => {
    await mockApi(page)
    await page.goto("/")
    const ready = page.getByRole("article").filter({ hasText: "Tela de evals" })
    await expect(ready).toContainText("Pronto")
    await expect(ready).toContainText('Você: Dizer "mergeia" para juntar o PR #18 à main')
    await expect(ready).toContainText("+2")
    const missing = page.getByRole("article").filter({ hasText: "Selo de status no card" })
    await expect(missing).toContainText("Falta: o product-design ainda precisa revisar")
    await expect(missing).not.toContainText("+")
    const menu = page.locator("[data-sidebar=sidebar]")
    await expect(menu.getByRole("button", { name: /Tela de evals/ })).toContainText("Pronto")
  })

  test("should keep the permission request ahead of the verdict", async ({ page }) => {
    const list = sessions.map((s) =>
      s.id === "webhook" ? { ...s, handoff: { ready: true, note: "", todo: ["mergear"] } } : s,
    )
    await mockApi(page, { list })
    await page.goto("/")
    const card = page.getByRole("article").filter({ hasText: "Webhook de pagamentos" })
    await expect(card).toContainText("uv run pytest tests/webhooks")
    await expect(card).not.toContainText("Você: mergear")
  })

  test("should allow a pending permission from the card", async ({ page }) => {
    const api = await mockApi(page)
    await page.goto("/")
    const card = page.getByRole("article").filter({ hasText: "Webhook de pagamentos" })
    await card.getByRole("button", { name: "Permitir", exact: true }).click()
    await expect
      .poll(() => api.posts)
      .toContainEqual({
        url: "/api/sessions/webhook/permission",
        body: { request_id: "p-webhook", allow: true, confirm_dangerous: false, remember: false },
      })
  })

  test("should ask a second tap before allowing a dangerous command", async ({ page }) => {
    const api = await mockApi(page)
    await page.goto("/")
    const card = page.getByRole("article").filter({ hasText: "Contrato do bot pool" })
    await card.getByRole("button", { name: "Permitir" }).click()
    expect(api.posts).toEqual([])
    await card.getByRole("button", { name: "Permitir mesmo assim" }).click()
    await expect
      .poll(() => api.posts)
      .toContainEqual({
        url: "/api/sessions/bot/permission",
        body: { request_id: "p-bot", allow: true, confirm_dangerous: true, remember: false },
      })
  })

  test("should open the conversation with its history", async ({ page }) => {
    await mockApi(page)
    await page.goto("/")
    await page.getByRole("button", { name: "Abrir conversa: Webhook de pagamentos" }).click()
    await expect(page).toHaveURL(/\/sessoes\/webhook$/)
    const main = page.getByRole("main")
    await expect(main).toContainText("Adicionei a checagem HMAC")
    await expect(main).toContainText("uv run pytest tests/webhooks")
    await expect(page.getByRole("textbox", { name: "Mensagem" })).toHaveCount(0)
    await page.getByRole("link", { name: "Painel" }).click()
    await expect(page).toHaveURL(/\/$/)
  })

  test("should switch sessions from the menu without leaving the conversation", async ({ page }) => {
    await mockApi(page)
    await page.goto("/sessoes/webhook")
    const menu = page.locator("[data-sidebar=sidebar]")
    await expect(menu.getByRole("button", { name: /Webhook de pagamentos/ })).toHaveAttribute("aria-current", "page")
    await menu.getByRole("button", { name: /Tela de evals/ }).click()
    await expect(page).toHaveURL(/\/sessoes\/evals$/)
    await expect(page.getByRole("heading", { level: 1, name: "Tela de evals: modo escuro" })).toBeVisible()
  })

  test("should format the reply instead of showing raw markdown", async ({ page }) => {
    await mockApi(page)
    await page.goto("/sessoes/evals")
    const main = page.getByRole("main")
    await expect(main.locator("strong", { hasText: "O que mudou:" })).toBeVisible()
    await expect(main.locator("li code", { hasText: "hmac.compare_digest" })).toBeVisible()
    await expect(main).not.toContainText("**O que mudou")
    await expect(main.locator("b")).toHaveCount(0)
    await expect(main).toContainText("<b>html cru fica texto</b>")
    const link = main.getByRole("link", { name: "https://github.com/exemplo/loja-api/pull/142" })
    await expect(link).toHaveAttribute("href", "https://github.com/exemplo/loja-api/pull/142")
    await expect(link).toHaveAttribute("target", "_blank")
  })

  test("should say what a tool does and show the raw command on demand", async ({ page }) => {
    await mockApi(page)
    await page.goto("/sessoes/evals")
    const row = page.getByRole("button", { name: "Ver o que mudou no handler" })
    await expect(page.getByText("git -C /home/dev/work/loja-api diff --stat -- src/webhooks")).toHaveCount(0)
    await row.click()
    await expect(page.getByText("git -C /home/dev/work/loja-api diff --stat -- src/webhooks")).toBeVisible()
    await expect(page.getByText("src/webhooks/pagamento.py | 12")).toBeVisible()
  })

  for (const [width, drawerWidth] of [
    [390, 390],
    [1440, 1296],
  ])
    test(`should open a page the session wrote in a sandboxed drawer at ${width}`, async ({ page }) => {
      await page.setViewportSize({ width, height: 900 })
      await mockApi(page, { conversation: artifactRun })
      await page.goto("/sessoes/evals")
      await expect(page.getByRole("button", { name: "Ver", exact: true })).toHaveCount(1)
      await page.getByRole("button", { name: "Ver", exact: true }).click()
      const drawer = page.getByRole("dialog", { name: "index.html" })
      await expect(drawer).toBeVisible()
      const frame = drawer.locator("iframe")
      const src = "/api/sessions/evals/artifact?path=%2Fhome%2Fdev%2Fcockpit%2F.previews%2Fidentidade%2Findex.html"
      await expect(frame).toHaveAttribute("src", src)
      await expect(frame).toHaveAttribute("sandbox", "allow-scripts")
      // The page fills the drawer under its header, not a collapsed strip.
      expect((await frame.boundingBox())?.height).toBeGreaterThan(780)
      await expect(page.frameLocator("iframe").getByRole("heading", { name: "Prévia da identidade" })).toBeVisible()
      await expect(drawer.getByRole("link", { name: "Abrir em aba nova" })).toHaveAttribute("href", src)
      // Full width on the phone, 90% on the PC: a page squeezed into a side panel is unreadable.
      expect((await drawer.boundingBox())?.width).toBeCloseTo(drawerWidth, 0)
      await drawer.getByRole("button", { name: "Fechar" }).click()
      await expect(drawer).toBeHidden()
    })

  test("should keep the viewer reachable when the actions fold", async ({ page }) => {
    const write = artifactRun[1]
    const folded = [
      artifactRun[0],
      ...actionRun.filter((e) => e.kind !== "assistant").slice(0, 4),
      write,
      artifactRun[2],
    ]
    await mockApi(page, { conversation: folded })
    await page.goto("/sessoes/evals")
    await expect(page.getByRole("button", { name: /\d+ ações/ })).toBeVisible()
    await page.getByRole("button", { name: "Ver", exact: true }).click()
    await expect(page.getByRole("dialog", { name: "index.html" })).toBeVisible()
  })

  test("should offer no viewer for a file that is not a page", async ({ page }) => {
    await mockApi(page, { conversation: actionRun })
    await page.goto("/sessoes/evals")
    await page.getByRole("button", { name: /6 ações/ }).click()
    await expect(page.getByRole("button", { name: "Ver", exact: true })).toHaveCount(0)
  })

  test("should fold a run of actions into one line", async ({ page }) => {
    await mockApi(page, { conversation: actionRun })
    await page.goto("/sessoes/evals")
    const group = page.getByRole("button", { name: /6 ações/ })
    await expect(group).toContainText("Rodar só os testes do webhook")
    await expect(page.getByRole("button", { name: "Lendo pagamento.py" })).toHaveCount(0)
    await group.click()
    await expect(page.getByRole("button", { name: "Lendo pagamento.py" })).toBeVisible()
  })

  test("should send a message when the session waits for one", async ({ page }) => {
    const api = await mockApi(page)
    await page.goto("/sessoes/evals")
    await page.getByRole("textbox", { name: "Mensagem" }).fill("Pode seguir")
    await page.getByRole("button", { name: "Enviar" }).click()
    await expect
      .poll(() => api.posts)
      .toContainEqual({ url: "/api/sessions/evals/messages", body: { text: "Pode seguir", images: [] } })
  })

  test("should resume a paused session when opening it", async ({ page }) => {
    const api = await mockApi(page)
    await page.goto("/sessoes/gree")
    await expect.poll(() => api.posts).toContainEqual({ url: "/api/sessions/gree/resume", body: {} })
    await expect(page.getByRole("textbox", { name: "Mensagem" })).toBeEnabled()
    expect(api.posts.filter((p) => p.url.endsWith("/resume"))).toHaveLength(1)
  })

  test("should not resume a session still open in the terminal", async ({ page }) => {
    const api = await mockApi(page)
    await page.goto("/sessoes/term-live")
    await expect(page.getByText("Aberta no terminal.")).toBeVisible()
    expect(api.posts).toEqual([])
  })

  test("should queue a message and stop a running session", async ({ page }) => {
    const api = await mockApi(page)
    await page.goto("/sessoes/codex")
    const box = page.getByRole("textbox", { name: "Mensagem" })
    await expect(box).toHaveAttribute("placeholder", "Entra na fila")
    await box.fill("Roda o lint também")
    await page.getByRole("button", { name: "Enviar", exact: true }).click()
    await expect
      .poll(() => api.posts)
      .toContainEqual({ url: "/api/sessions/codex/messages", body: { text: "Roda o lint também", images: [] } })
    await page.getByRole("button", { name: "Parar", exact: true }).click()
    await expect.poll(() => api.posts).toContainEqual({ url: "/api/sessions/codex/interrupt", body: {} })
  })

  test("should show what the running turn is doing", async ({ page }) => {
    await mockApi(page)
    await page.goto("/sessoes/codex")
    await expect(page.getByLabel("Trabalhando")).toHaveText(/Rodando os testes de captura\s*1m 12s\s*↓ 3,4\smil/)
    await page.goto("/sessoes/evals")
    await expect(page.getByLabel("Trabalhando")).toHaveCount(0)
  })

  test("should group what waits in the queue and read it now", async ({ page }) => {
    const api = await mockApi(page, { list: queuedSessions, conversation: queuedRun })
    await page.goto("/sessoes/codex")
    const queue = page.getByRole("region", { name: "Na fila" })
    await expect(queue.getByRole("button", { name: /^Depois disso|^E atualiza/ })).toHaveCount(2)
    // The actions wait for a tap on the message.
    await expect(queue.getByRole("button", { name: "Enviar agora" })).toHaveCount(0)
    await queue.getByRole("button", { name: /^Depois disso/ }).click()
    await queue.getByRole("button", { name: "Enviar agora" }).click()
    await expect.poll(() => api.posts).toContainEqual({ url: "/api/sessions/codex/queue/read", body: {} })
    await queue.getByRole("button", { name: /^E atualiza/ }).click()
    await queue.getByRole("button", { name: "Tirar da fila" }).click()
    await expect.poll(() => api.posts).toContainEqual({ url: "/api/sessions/codex/queue/q-readme/cancel", body: {} })
    expect(api.posts.map((p) => p.url)).not.toContain("/api/sessions/codex/interrupt")
  })

  test("should keep the page itself from scrolling under a long running conversation", async ({ page }) => {
    const running = {
      kind: "tool_use",
      text: "Rodar a suíte inteira",
      at: NOW.toISOString(),
      tool: "Bash",
      detail: "pytest",
    }
    await mockApi(page, { conversation: [...longConversation, running] })
    await page.goto("/sessoes/codex")
    await expect(page.getByText("Rodando há")).toBeAttached()
    expect(await page.evaluate(() => document.documentElement.scrollHeight)).toBeLessThanOrEqual(
      page.viewportSize()?.height ?? 0,
    )
  })

  test("should take a queued message back to the box to edit it, ahead of the draft", async ({ page }) => {
    const api = await mockApi(page, { list: queuedSessions, conversation: queuedRun })
    await page.goto("/sessoes/codex")
    const box = page.getByRole("textbox", { name: "Mensagem" })
    await box.fill("e o changelog")
    const queue = page.getByRole("region", { name: "Na fila" })
    await queue.getByRole("button", { name: /^Depois disso/ }).click()
    await queue.getByRole("button", { name: "Editar" }).click()
    await expect.poll(() => api.posts).toContainEqual({ url: "/api/sessions/codex/queue/q-lint/cancel", body: {} })
    await expect(box).toHaveValue("Depois disso, roda o lint também.\n\ne o changelog")
    await expect(box).toBeFocused()
  })

  test("should keep a long queued message on one line inside the screen", async ({ page }) => {
    await page.setViewportSize({ width: 390, height: 844 })
    await mockApi(page, { list: queuedSessions, conversation: queuedRun })
    await page.goto("/sessoes/codex")
    const line = await page.getByRole("button", { name: /^E atualiza/ }).boundingBox()
    expect(line?.x).toBeGreaterThanOrEqual(16)
    expect(line?.height).toBeLessThan(40)
  })

  test("should read the queue with Ctrl+Enter on an empty box", async ({ page }) => {
    const api = await mockApi(page, { list: queuedSessions, conversation: queuedRun })
    await page.goto("/sessoes/codex")
    await page.getByRole("textbox", { name: "Mensagem" }).press("Control+Enter")
    await expect.poll(() => api.posts).toContainEqual({ url: "/api/sessions/codex/queue/read", body: {} })
    expect(api.posts.filter((p) => p.url.endsWith("/messages"))).toEqual([])
  })

  test("should leave a queued message out of the conversation until it is picked up", async ({ page }) => {
    await mockApi(page)
    await page.goto("/sessoes/codex")
    const box = page.getByRole("textbox", { name: "Mensagem" })
    await box.fill("roda o lint também")
    await box.press("Enter")
    await expect(box).toHaveValue("")
    await expect(page.getByText("roda o lint também")).toHaveCount(0)
  })

  test("should send the running command to the background", async ({ page }) => {
    const api = await mockApi(page, { list: queuedSessions, conversation: queuedRun })
    await page.goto("/sessoes/codex")
    await page.getByRole("button", { name: "Mandar o comando ao segundo plano" }).click()
    await expect.poll(() => api.posts).toContainEqual({ url: "/api/sessions/codex/background", body: {} })
    await page.keyboard.press("Control+b")
    await expect.poll(() => api.posts.filter((p) => p.url.endsWith("/background")).length).toBe(2)
    await page.goto("/sessoes/evals")
    await expect(page.getByRole("button", { name: "Mandar o comando ao segundo plano" })).toHaveCount(0)
  })

  test("should stop and send now from a button on the phone", async ({ page }) => {
    const api = await mockApi(page)
    await page.goto("/sessoes/codex")
    await expect(page.getByRole("button", { name: "Parar e enviar agora" })).toHaveCount(0)
    await page.getByRole("textbox", { name: "Mensagem" }).fill("para, usa o outro arquivo")
    await expect(page.getByRole("button", { name: "Parar", exact: true })).toHaveCount(0)
    await page.getByRole("button", { name: "Parar e enviar agora" }).click()
    await expect
      .poll(() => api.posts)
      .toContainEqual({
        url: "/api/sessions/codex/messages",
        body: { text: "para, usa o outro arquivo", images: [], now: true },
      })
  })

  test("should send a screenshot with the message", async ({ page }) => {
    const api = await mockApi(page)
    await page.goto("/sessoes/evals")
    const png = Buffer.from("iVBORw0KGgo=", "base64")
    await page.getByTestId("file-picker").setInputFiles({ name: "print.png", mimeType: "image/png", buffer: png })
    await expect(page.getByRole("img", { name: "print.png" })).toBeVisible()
    await page.getByRole("button", { name: "Enviar" }).click()
    await expect
      .poll(() => api.posts)
      .toContainEqual({
        url: "/api/sessions/evals/messages",
        body: { text: "", images: [{ media_type: "image/png", data: "iVBORw0KGgo=" }] },
      })
    await expect(page.getByRole("img", { name: "print.png" })).toHaveCount(0)
  })

  test("should send any other file to be saved for Claude", async ({ page }) => {
    const api = await mockApi(page)
    await page.goto("/sessoes/evals")
    const pdf = Buffer.from("%PDF-1.4")
    await page.getByTestId("file-picker").setInputFiles({ name: "nota.pdf", mimeType: "application/pdf", buffer: pdf })
    const attached = page.getByRole("list", { name: "Anexos" })
    await expect(attached).toContainText("nota.pdf")
    await expect(attached).toContainText("8 B")
    await page.getByRole("textbox", { name: "Mensagem" }).fill("lê isso")
    await page.getByRole("button", { name: "Enviar" }).click()
    await expect
      .poll(() => api.posts)
      .toContainEqual({
        url: "/api/sessions/evals/messages",
        body: { text: "lê isso", images: [], files: [{ name: "nota.pdf", data: pdf.toString("base64") }] },
      })
    await expect(page.getByRole("list", { name: "Arquivos" })).toContainText("nota.pdf")
    await expect(attached).toHaveCount(0)
  })

  test("should refuse a file over 10 MB and keep the rest", async ({ page }) => {
    await mockApi(page)
    await page.goto("/sessoes/evals")
    await page.getByTestId("file-picker").setInputFiles([
      { name: "grande.zip", mimeType: "application/zip", buffer: Buffer.alloc(10 * 1024 * 1024 + 1) },
      { name: "pequeno.txt", mimeType: "text/plain", buffer: Buffer.from("oi") },
    ])
    await expect(page.getByText("grande.zip passa de 10 MB. Mande um arquivo menor.")).toBeVisible()
    await expect(page.getByRole("list", { name: "Anexos" })).toContainText("pequeno.txt")
    await expect(page.getByRole("list", { name: "Anexos" })).not.toContainText("grande.zip")
  })

  test("should keep only five attachments", async ({ page }) => {
    await mockApi(page)
    await page.goto("/sessoes/evals")
    const files = Array.from({ length: 6 }, (_, i) => ({
      name: `n${i}.txt`,
      mimeType: "text/plain",
      buffer: Buffer.from("x"),
    }))
    await page.getByTestId("file-picker").setInputFiles(files)
    await expect(page.getByText("Máximo de 5 anexos por mensagem.")).toBeVisible()
    await expect(page.getByRole("list", { name: "Anexos" }).getByRole("listitem")).toHaveCount(5)
    await expect(page.getByText("Chegou ao máximo de 5 anexos.")).toBeVisible()
  })

  test("should keep both of two files picked in a row", async ({ page }) => {
    await mockApi(page)
    await page.goto("/sessoes/evals")
    const picker = page.getByTestId("file-picker")
    // The first is big enough to still be reading when the second comes in.
    await picker.setInputFiles({
      name: "grande.bin",
      mimeType: "application/octet-stream",
      buffer: Buffer.alloc(9_000_000),
    })
    await picker.setInputFiles({ name: "pequeno.txt", mimeType: "text/plain", buffer: Buffer.from("oi") })
    const attached = page.getByRole("list", { name: "Anexos" })
    await expect(attached).toContainText("grande.bin")
    await expect(attached).toContainText("pequeno.txt")
  })

  test("should attach a file dropped on the conversation", async ({ page }) => {
    await mockApi(page)
    await page.goto("/sessoes/evals")
    const box = page.getByRole("textbox", { name: "Mensagem" })
    const transfer = await page.evaluateHandle(() => {
      const data = new DataTransfer()
      data.items.add(new File(["a;b"], "planilha.csv", { type: "text/csv" }))
      return data
    })
    await page.getByRole("heading", { level: 1 }).dispatchEvent("dragover", { dataTransfer: transfer })
    await expect(page.getByText("Solte para anexar")).toBeVisible()
    await box.dispatchEvent("drop", { dataTransfer: transfer })
    await expect(page.getByText("Solte para anexar")).toHaveCount(0)
    await expect(page.getByRole("list", { name: "Anexos" })).toContainText("planilha.csv")
  })

  test("should copy a code block whole", async ({ page, context }) => {
    await context.grantPermissions(["clipboard-read", "clipboard-write"])
    await mockApi(page, { conversation: codeRun })
    await page.goto("/sessoes/evals")
    await expect(page.getByRole("button", { name: "Copiar" })).toHaveCount(2)
    await page.getByRole("button", { name: "Copiar" }).first().click()
    await expect(page.getByRole("button", { name: "Copiado" })).toBeVisible()
    expect(await page.evaluate(() => navigator.clipboard.readText())).toBe(
      "sed -i 's/^APPLY = False/APPLY = True/' /tmp/fit/cancel_orphan_debits.py\n" +
        "PYTHONPATH=src uv run python /tmp/fit/cancel_orphan_debits.py\n",
    )
  })

  test("should fold the conversation summary into one line", async ({ page }) => {
    await mockApi(page, { conversation: summaryRun })
    await page.goto("/sessoes/evals")
    const line = page.getByRole("button", { name: "Conversa resumida para liberar espaço" })
    await expect(page.getByText("Primary Request")).toBeHidden()
    await line.click()
    await expect(line).toHaveAttribute("aria-expanded", "true")
    await expect(page.getByText("Primary Request")).toBeVisible()
  })

  test("should show the files a message carried", async ({ page }) => {
    await mockApi(page, { conversation: fileRun })
    await page.goto("/sessoes/evals")
    const files = page.getByRole("list", { name: "Arquivos" })
    await expect(files.first()).toContainText("pagamentos-dezembro.xlsx")
    await expect(files.last()).toContainText("pedidos.csv")
  })

  test("should switch the permission mode from the phone", async ({ page }) => {
    const api = await mockApi(page)
    await page.goto("/sessoes/evals")
    await openMore(page)
    await page.getByRole("button", { name: "Modo: Pedir permissão" }).click()
    await page.getByRole("menuitemradio", { name: /Auto/ }).click()
    await expect.poll(() => api.posts).toContainEqual({ url: "/api/sessions/evals/mode", body: { mode: "auto" } })
    await expect(page.getByRole("button", { name: "Modo: Auto" })).toBeVisible()
  })

  test("should switch the model and back to the default", async ({ page }) => {
    const api = await mockApi(page)
    await page.goto("/sessoes/evals")
    await openMore(page)
    await page.getByRole("button", { name: "Modelo: Padrão" }).click()
    await page.getByRole("menuitemradio", { name: /Haiku/ }).click()
    await expect.poll(() => api.posts).toContainEqual({ url: "/api/sessions/evals/model", body: { model: "haiku" } })
    await page.getByRole("button", { name: "Modelo: Haiku" }).click()
    await page.getByRole("menuitemradio", { name: /Padrão/ }).click()
    await expect.poll(() => api.posts).toContainEqual({ url: "/api/sessions/evals/model", body: { model: null } })
  })

  test("should switch the effort and back to the default", async ({ page }) => {
    const api = await mockApi(page)
    await page.goto("/sessoes/evals")
    await openMore(page)
    await page.getByRole("button", { name: "Esforço: Padrão" }).click()
    await page.getByRole("menuitemradio", { name: /Máximo/ }).click()
    await expect.poll(() => api.posts).toContainEqual({ url: "/api/sessions/evals/effort", body: { effort: "max" } })
    await page.getByRole("button", { name: "Esforço: Máximo" }).click()
    await page.getByRole("menuitemradio", { name: /Padrão/ }).click()
    await expect.poll(() => api.posts).toContainEqual({ url: "/api/sessions/evals/effort", body: { effort: null } })
  })

  test("should send a command from the menu and keep the draft", async ({ page }) => {
    const api = await mockApi(page)
    await page.goto("/sessoes/evals")
    const box = page.getByRole("textbox", { name: "Mensagem" })
    await box.fill("rascunho")
    await openMore(page)
    await page.getByRole("button", { name: "Comandos" }).click()
    await page.getByRole("menuitem", { name: /Compactar conversa/ }).click()
    await expect
      .poll(() => api.posts)
      .toContainEqual({ url: "/api/sessions/evals/messages", body: { text: "/compact", images: [] } })
    await expect(box).toHaveValue("rascunho")
  })

  test("should restart a waiting session right away", async ({ page }) => {
    const api = await mockApi(page)
    await page.goto("/sessoes/evals")
    await openMore(page)
    await page.getByRole("button", { name: "Comandos" }).click()
    await page.getByRole("menuitem", { name: /Reiniciar sessão/ }).click()
    await expect.poll(() => api.posts).toContainEqual({ url: "/api/sessions/evals/restart", body: {} })
    await expect(page.getByText("Sessão reiniciada")).toBeVisible()
  })

  test("should ask before restarting a running session", async ({ page }) => {
    const api = await mockApi(page)
    await page.goto("/sessoes/codex")
    await openMore(page)
    await page.getByRole("button", { name: "Comandos" }).click()
    await page.getByRole("menuitem", { name: /Reiniciar sessão/ }).click()
    const dialog = page.getByRole("alertdialog", { name: "Reiniciar agora?" })
    await dialog.getByRole("button", { name: "Cancelar" }).click()
    expect(api.posts.filter((p) => p.url.endsWith("/restart"))).toEqual([])
    await openMore(page)
    await page.getByRole("button", { name: "Comandos" }).click()
    await page.getByRole("menuitem", { name: /Reiniciar sessão/ }).click()
    await dialog.getByRole("button", { name: "Reiniciar" }).click()
    await expect.poll(() => api.posts.filter((p) => p.url.endsWith("/restart"))).toHaveLength(1)
  })

  test("should list the MCP servers with the broken ones first", async ({ page }) => {
    await mockApi(page)
    await page.goto("/sessoes/evals")
    await openMore(page)
    await page.getByRole("button", { name: "Comandos" }).click()
    await page.getByRole("menuitem", { name: /Ver MCPs/ }).click()
    const rows = page.getByRole("list", { name: "Servidores MCP" }).getByRole("listitem")
    await expect(rows.first()).toContainText("jira")
    await expect(rows.first()).toContainText("Falhou")
    await expect(rows.nth(1)).toContainText("Faça login pelo terminal")
    await expect(rows).toHaveCount(8)
  })

  test("should retry reading the MCP servers after an error", async ({ page }) => {
    await mockApi(page, { mcp: "error" })
    await page.goto("/sessoes/evals")
    await openMore(page)
    await page.getByRole("button", { name: "Comandos" }).click()
    await page.getByRole("menuitem", { name: /Ver MCPs/ }).click()
    await expect(page.getByText("Não deu para ler os MCPs")).toBeVisible()
  })

  test("should offer the open PR and leave a review target to type", async ({ page }) => {
    const api = await mockApi(page)
    await page.goto("/sessoes/evals")
    await openMore(page)
    await page.getByRole("button", { name: "Comandos" }).click()
    await page.getByRole("menuitem", { name: /Revisar o PR #142/ }).click()
    await expect
      .poll(() => api.posts)
      .toContainEqual({ url: "/api/sessions/evals/messages", body: { text: "/code-review 142", images: [] } })
    await openMore(page)
    await page.getByRole("button", { name: "Comandos" }).click()
    await page.getByRole("menuitem", { name: /Revisar outro alvo/ }).click()
    const box = page.getByRole("textbox", { name: "Mensagem" })
    await expect(box).toHaveValue("/code-review ")
    await box.fill("src/app.py")
    await openMore(page)
    await page.getByRole("button", { name: "Comandos" }).click()
    await page.getByRole("menuitem", { name: /Revisar outro alvo/ }).click()
    await expect(box).toHaveValue("/code-review src/app.py")
    expect(api.posts.filter((p) => p.url.endsWith("/messages"))).toHaveLength(1)
  })

  test("should suggest slash commands and fill the box without sending", async ({ page }) => {
    const api = await mockApi(page)
    await page.goto("/sessoes/evals")
    const box = page.getByRole("textbox", { name: "Mensagem" })
    await box.fill("/comp")
    const list = page.getByRole("list", { name: "Comandos" })
    await expect(list.getByRole("button")).toHaveText(["/compact"])
    await list.getByRole("button", { name: "/compact" }).click()
    await expect(box).toHaveValue("/compact ")
    await expect(list).toHaveCount(0)
    expect(api.posts.filter((p) => p.url.endsWith("/messages"))).toEqual([])
  })

  test("should pick a slash command with the keyboard", async ({ page }) => {
    await mockApi(page)
    await page.goto("/sessoes/evals")
    const box = page.getByRole("textbox", { name: "Mensagem" })
    await box.fill("/rev")
    await box.press("ArrowDown")
    await expect(page.getByRole("button", { name: "/security-review" })).toHaveAttribute("aria-current", "true")
    await box.press("Enter")
    await expect(box).toHaveValue("/security-review ")
  })

  test("should not suggest commands for a slash inside the text", async ({ page }) => {
    await mockApi(page)
    await page.goto("/sessoes/evals")
    await page.getByRole("textbox", { name: "Mensagem" }).fill("abre src/app")
    await expect(page.getByRole("list", { name: "Comandos" })).toHaveCount(0)
    await page.getByRole("textbox", { name: "Mensagem" }).fill("/zzz")
    await expect(page.getByText("Nenhum comando com esse nome")).toBeVisible()
  })

  test("should show how full the context is and warn near the limit", async ({ page }) => {
    const at = (percent: number | null) =>
      sessions.map((s) => (s.id === "webhook" ? { ...s, context_percent: percent } : s))
    await mockApi(page, { list: at(62) })
    await page.goto("/sessoes/webhook")
    await expect(page.getByLabel("Contexto usado: 62%")).toBeVisible()
    await expect(page.getByText("Contexto em")).toHaveCount(0)

    // It rounds to the limit: one of the two must always show.
    await mockApi(page, { list: at(84.6) })
    await page.reload()
    await expect(page.getByRole("alert").filter({ hasText: "Contexto em 85%" })).toBeVisible()
    await expect(page.getByLabel(/Contexto usado/)).toHaveCount(0)
    await page.getByRole("button", { name: "O que isso quer dizer" }).click()
    await expect(page.getByText("Perto do limite o Claude compacta sozinho")).toBeVisible()
    // A permission is pending here, so a message cannot go now.
    await expect(page.getByRole("button", { name: "Compactar" })).toHaveCount(0)

    await mockApi(page, { list: at(null) })
    await page.reload()
    await expect(page.getByRole("heading", { name: "Webhook de pagamentos" })).toBeVisible()
    await expect(page.getByLabel(/Contexto usado/)).toHaveCount(0)
  })

  test("should compact once from the context warning", async ({ page }) => {
    const full = sessions.map((s) => ({ ...s, context_percent: 91 }))
    const api = await mockApi(page, { list: full })
    await page.goto("/sessoes/evals")
    await page.getByRole("button", { name: "Compactar" }).click()
    await expect(page.getByRole("button", { name: "Compactando…" })).toBeDisabled()
    expect(api.posts.filter((p) => p.url.endsWith("/messages")).map((p) => p.body)).toMatchObject([
      { text: "/compact" },
    ])

    // Running, it waits in the queue: no second one until it goes.
    await mockApi(page, { list: full.map((s) => ({ ...s, queue: [{ id: "q1", text: "/compact" }] })) })
    await page.goto("/sessoes/codex")
    await expect(page.getByRole("button", { name: "Compactando…" })).toBeDisabled()
  })

  test("should allow a command for the rest of the session", async ({ page }) => {
    const api = await mockApi(page)
    await page.goto("/sessoes/webhook")
    await expect(page.getByText("Vale para:")).toBeVisible()
    await expect(page.getByText("uv run pytest:*", { exact: true })).toBeVisible()
    await page.getByRole("button", { name: "Permitir sempre nesta sessão" }).click()
    await expect
      .poll(() => api.posts)
      .toContainEqual({
        url: "/api/sessions/webhook/permission",
        body: { request_id: "p-webhook", allow: true, confirm_dangerous: false, remember: true },
      })
    await expect(page.getByText("Liberado até fechar a sessão: uv run pytest:*")).toBeVisible()
  })

  test("should not offer to always allow a dangerous command", async ({ page }) => {
    await mockApi(page)
    await page.goto("/sessoes/bot")
    await expect(page.getByRole("button", { name: "Permitir sempre nesta sessão" })).toHaveCount(0)
  })

  test("should show how much of each plan is used", async ({ page }) => {
    await mockApi(page, { usage })
    await page.goto("/")
    const strip = page.getByRole("region", { name: "Uso do plano" })
    await expect(strip.getByRole("meter", { name: "5 horas: 86% usado" })).toBeVisible()
    await expect(strip.getByRole("meter")).toHaveCount(4)
    await expect(strip).toContainText("Renova às")
  })

  test("should hide the plan usage when there is none", async ({ page }) => {
    await mockApi(page)
    await page.goto("/")
    await expect(page.getByRole("heading", { name: "Esperando você" })).toBeVisible()
    await expect(page.getByRole("region", { name: "Uso do plano" })).toHaveCount(0)
  })

  test("should list what changed in the folder with the pull request", async ({ page }) => {
    await mockApi(page)
    await page.goto("/sessoes/webhook")
    await page.getByRole("button", { name: "Mais ações" }).click()
    await page.getByRole("menuitem", { name: "Ver mudanças" }).click()
    const sheet = page.getByRole("dialog", { name: "Mudanças" })
    await expect(sheet).toContainText("feat/webhook-retry-com-backoff-exponencial")
    await expect(sheet.getByRole("link", { name: /PR #142/ })).toHaveAttribute(
      "href",
      "https://github.com/exemplo/loja-api/pull/142",
    )
    await expect(sheet).toContainText("CI rodando")
    const files = sheet.getByRole("list", { name: "Arquivos alterados" }).getByRole("listitem")
    await expect(files).toHaveCount(10)
    await expect(files.first()).toContainText("+48−12")
    await expect(files.nth(1)).not.toContainText("−")
  })

  test("should say when nothing changed or the folder is not a repository", async ({ page }) => {
    await mockApi(page, { changes: { repo: true, branch: "main", files: [], pr: null } })
    await page.goto("/sessoes/webhook")
    await page.getByRole("button", { name: "Mais ações" }).click()
    await page.getByRole("menuitem", { name: "Ver mudanças" }).click()
    await expect(page.getByText("Nada mudou desde o último commit.")).toBeVisible()
    await page.getByRole("button", { name: "Fechar" }).click()
    await page.unroute("**/api/sessions**")
    await mockApi(page, { changes: { repo: false, branch: null, files: [], pr: null } })
    await page.getByRole("button", { name: "Mais ações" }).click()
    await page.getByRole("menuitem", { name: "Ver mudanças" }).click()
    await expect(page.getByText("Esta pasta não é um repositório git.")).toBeVisible()
  })

  test("should retry reading the changes after an error", async ({ page }) => {
    await mockApi(page, { changes: "error" })
    await page.goto("/sessoes/webhook")
    await page.getByRole("button", { name: "Mais ações" }).click()
    await page.getByRole("menuitem", { name: "Ver mudanças" }).click()
    await expect(page.getByRole("alert").filter({ hasText: "Não deu para ler as mudanças" })).toBeVisible()
    await page.unroute("**/api/sessions**")
    await mockApi(page)
    await page.getByRole("button", { name: "Tentar de novo" }).click()
    await expect(page.getByRole("list", { name: "Arquivos alterados" })).toBeVisible()
  })

  test("should archive a session and undo it", async ({ page }) => {
    const api = await mockApi(page)
    await page.goto("/sessoes/webhook")
    await page.getByRole("button", { name: "Mais ações" }).click()
    await page.getByRole("menuitem", { name: "Arquivar" }).click()
    await expect(page.getByText("Sessão arquivada")).toBeVisible()
    expect(api.posts.filter((p) => p.url.endsWith("/archive")).map((p) => p.body)).toEqual([{ archived: true }])
    await page.getByRole("button", { name: "Desfazer" }).click()
    await expect
      .poll(() => api.posts.filter((p) => p.url.endsWith("/archive")).map((p) => p.body))
      .toEqual([{ archived: true }, { archived: false }])
  })

  test("should rename a session", async ({ page }) => {
    const api = await mockApi(page)
    await page.goto("/sessoes/webhook")
    await page.getByRole("button", { name: "Mais ações" }).click()
    await page.getByRole("menuitem", { name: "Renomear" }).click()
    const name = page.getByRole("textbox", { name: "Nome" })
    await expect(name).toHaveValue("Webhook de pagamentos")
    await name.fill("  Assinatura HMAC  ")
    await page.getByRole("button", { name: "Salvar nome" }).click()
    await expect(page.getByRole("heading", { name: "Assinatura HMAC" })).toBeVisible()
    expect(api.posts.at(-1)).toEqual({ url: "/api/sessions/webhook/title", body: { title: "Assinatura HMAC" } })
  })

  test("should keep archived sessions folded away on the board", async ({ page }) => {
    await mockApi(page, { list: withArchived })
    await page.goto("/")
    await expect(page.getByRole("heading", { name: "Esperando você" })).toBeVisible()
    await expect(page.getByText("Migração do banco de pagamentos")).toHaveCount(0)
    await page.getByRole("button", { name: "Arquivadas (3)" }).last().click()
    await expect(page.getByRole("region", { name: "Arquivadas" })).toContainText("Migração do banco de pagamentos")
  })

  test("should open an archived session without resuming it", async ({ page }) => {
    const api = await mockApi(page, { list: withArchived })
    await page.goto("/sessoes/arq-0")
    await expect(page.getByText("Arquivada: fora do painel.")).toBeVisible()
    await page.waitForTimeout(300)
    expect(api.posts.filter((p) => p.url.endsWith("/resume"))).toEqual([])
  })

  test("should show the plan and approve it", async ({ page }) => {
    const api = await mockApi(page, { list: [...sessions, planSession], conversation: planConversation })
    await page.goto("/sessoes/plano")
    await expect(page.getByRole("region", { name: "Plano" })).toContainText("hmac.compare_digest")
    await expect(page.getByText("Plano pronto. Aprovar?")).toBeVisible()
    await page.getByRole("button", { name: "Aprovar plano" }).click()
    await expect
      .poll(() => api.posts)
      .toContainEqual({
        url: "/api/sessions/plano/permission",
        body: { request_id: "p-plan", allow: true, confirm_dangerous: false, remember: false },
      })
  })

  test("should ask what to change when the plan is sent back", async ({ page }) => {
    const api = await mockApi(page, { list: [...sessions, planSession], conversation: planConversation })
    await page.goto("/sessoes/plano")
    await page.getByRole("button", { name: "Pedir mudanças" }).click()
    await expect
      .poll(() => api.posts)
      .toContainEqual({
        url: "/api/sessions/plano/permission",
        body: { request_id: "p-plan", allow: false, confirm_dangerous: false, remember: false },
      })
    const box = page.getByRole("textbox", { name: "Mensagem" })
    await expect(box).toHaveAttribute("placeholder", "O que mudar no plano?")
    await expect(box).toBeFocused()
  })

  test("should answer a single question with one tap", async ({ page }) => {
    const api = await mockApi(page, { list: [...sessions, askSession] })
    await page.goto("/sessoes/pergunta")
    await expect(page.getByRole("button", { name: "Responder" })).toBeDisabled()
    await page.getByRole("radio", { name: /SQLite/ }).click()
    await expect(page.getByRole("radio", { name: /SQLite/ })).toHaveAttribute("aria-checked", "true")
    await page.getByRole("button", { name: "Responder" }).click()
    await expect
      .poll(() => api.posts)
      .toContainEqual({
        url: "/api/sessions/pergunta/answers",
        body: { request_id: "p-pergunta", answers: { "Onde guardar as sessões que o cockpit cria?": "SQLite" } },
      })
  })

  test("should take a written answer in place of the options", async ({ page }) => {
    const api = await mockApi(page, { list: [...sessions, askSession] })
    await page.goto("/sessoes/pergunta")
    await page.getByRole("radio", { name: /SQLite/ }).click()
    await page.getByRole("button", { name: "Outra resposta" }).click()
    await expect(page.getByRole("radio", { name: /SQLite/ })).toHaveAttribute("aria-checked", "false")
    await page.getByRole("textbox", { name: "Sua resposta" }).fill("  Postgres  ")
    await page.getByRole("button", { name: "Responder" }).click()
    await expect
      .poll(() => api.posts)
      .toContainEqual({
        url: "/api/sessions/pergunta/answers",
        body: { request_id: "p-pergunta", answers: { "Onde guardar as sessões que o cockpit cria?": "Postgres" } },
      })
  })

  test("should walk through several questions and join multiple choices", async ({ page }) => {
    const api = await mockApi(page, { list: [...sessions, askManySession] })
    await page.goto("/sessoes/perguntas")
    await expect(page.getByText("Pergunta 1 de 4")).toBeVisible()
    await page.getByRole("radio", { name: /Arquivo JSON/ }).click()
    await expect(page.getByText("Pergunta 2 de 4")).toBeVisible()
    await page.getByRole("checkbox", { name: /Sessão caiu/ }).click()
    await page.getByRole("checkbox", { name: /Pedido de permissão/ }).click()
    await page.getByRole("button", { name: "Outra resposta" }).click()
    await page.getByRole("textbox", { name: "Sua resposta" }).fill("Quando o CI quebrar")
    await page.getByRole("button", { name: "Continuar" }).click()
    await page.getByRole("button", { name: "Voltar" }).click()
    await expect(page.getByRole("checkbox", { name: /Sessão caiu/ })).toHaveAttribute("aria-checked", "true")
    await page.getByRole("button", { name: "Continuar" }).click()
    await page.getByRole("radio", { name: /Na hora/ }).click()
    await page.getByRole("radio", { name: /Não/ }).click()
    await page.getByRole("button", { name: "Responder" }).click()
    await expect
      .poll(() => api.posts)
      .toContainEqual({
        url: "/api/sessions/perguntas/answers",
        body: {
          request_id: "p-perguntas",
          answers: {
            "Onde guardar as sessões que o cockpit cria?": "Arquivo JSON",
            "Quais avisos devem chegar no celular?": "Sessão caiu, Pedido de permissão, Quando o CI quebrar",
            "Quanto tempo esperar antes de avisar?": "Na hora",
            "Agrupar avisos da mesma sessão?": "Não",
          },
        },
      })
  })

  test("should skip the questions as a denial", async ({ page }) => {
    const api = await mockApi(page, { list: [...sessions, askSession] })
    await page.goto("/sessoes/pergunta")
    await page.getByRole("button", { name: "Pular" }).click()
    await expect
      .poll(() => api.posts)
      .toContainEqual({
        url: "/api/sessions/pergunta/permission",
        body: { request_id: "p-pergunta", allow: false, confirm_dangerous: false, remember: false },
      })
  })

  test("should send the card's answer button to the conversation", async ({ page }) => {
    await mockApi(page, { list: [askManySession, ...sessions] })
    await page.goto("/")
    const card = page.getByRole("article").filter({ hasText: "Notificações no celular" })
    await expect(card).toContainText("+3 perguntas")
    await expect(card.getByRole("button", { name: "Permitir" })).toHaveCount(0)
    await card.getByRole("button", { name: "Responder" }).click()
    await expect(page).toHaveURL(/\/sessoes\/perguntas$/)
  })

  test("should keep a draft across a reload", async ({ page }) => {
    await mockApi(page)
    await page.goto("/sessoes/evals")
    await page.getByRole("textbox", { name: "Mensagem" }).fill("rascunho pela metade")
    await page.reload()
    await expect(page.getByRole("textbox", { name: "Mensagem" })).toHaveValue("rascunho pela metade")
    await page.getByRole("button", { name: "Enviar" }).click()
    await expect(page.getByRole("textbox", { name: "Mensagem" })).toHaveValue("")
    await page.reload()
    await expect(page.getByRole("textbox", { name: "Mensagem" })).toHaveValue("")
  })

  test("should say when the session is not found", async ({ page }) => {
    await mockApi(page)
    await page.goto("/sessoes/nao-existe")
    await expect(page.getByText("Sessão não encontrada")).toBeVisible()
  })

  test("should show the first-use empty state", async ({ page }) => {
    await mockApi(page, { list: [] })
    await page.goto("/")
    await expect(page.getByText("Nenhuma sessão ainda")).toBeVisible()
  })

  test("should show the error state with a retry", async ({ page }) => {
    await mockApi(page, { list: "error" })
    await page.goto("/")
    await expect(page.getByRole("alert").filter({ hasText: "Não deu para falar com o cockpit" })).toBeVisible()
    await expect(page.getByRole("button", { name: "Tentar de novo" })).toBeVisible()
  })

  test("should explain an invalid folder when creating a session", async ({ page }) => {
    await mockApi(page)
    await page.goto("/")
    await page.getByRole("button", { name: "Nova sessão" }).last().click()
    await page.getByRole("textbox", { name: "Pasta" }).fill("/nao/existe")
    await page.getByLabel("Primeira mensagem").fill("Oi")
    await page.getByRole("button", { name: "Criar sessão" }).click()
    await expect(page.getByRole("alert")).toContainText("Essa pasta não existe")
  })

  test("should not ask for the account on a machine with one login", async ({ page }) => {
    const api = await mockApi(page, { accounts: ["work"] })
    await page.goto("/")
    await expect(page.getByRole("heading", { name: "Esperando você" })).toBeVisible()
    await page.getByRole("button", { name: "Nova sessão" }).last().click()
    await page.getByRole("textbox", { name: "Pasta" }).fill("/home/dev/vitrine")
    await page.getByLabel("Primeira mensagem").fill("Oi")
    await expect(page.getByRole("group", { name: "Conta" })).toHaveCount(0)
    await page.getByRole("button", { name: "Criar sessão" }).click()
    await expect.poll(() => api.posts.at(-1)?.body).toMatchObject({ account: "work" })
  })

  test("should retry a create that lost its answer as the same request", async ({ page }) => {
    await mockApi(page, { accounts: ["work"] })
    const ids: unknown[] = []
    await page.route("**/api/sessions", (route) => {
      if (route.request().method() !== "POST") return route.fallback()
      ids.push(route.request().postDataJSON().request_id)
      return ids.length === 1 ? route.abort() : route.fallback()
    })
    await page.goto("/")
    await expect(page.getByRole("heading", { name: "Esperando você" })).toBeVisible()
    await page.getByRole("button", { name: "Nova sessão" }).last().click()
    await page.getByRole("textbox", { name: "Pasta" }).fill("/home/dev/vitrine")
    await page.getByLabel("Primeira mensagem").fill("Oi")
    await page.getByRole("button", { name: "Criar sessão" }).click()
    await expect(page.getByText("O cockpit não respondeu.", { exact: false })).toBeVisible()
    await page.getByRole("button", { name: "Criar sessão" }).click()
    await expect.poll(() => ids.length).toBe(2)
    expect(ids[0]).toEqual(expect.any(String))
    expect(ids[1]).toBe(ids[0])
  })

  test("should start a session with a file attached", async ({ page }) => {
    const api = await mockApi(page)
    await page.goto("/")
    await expect(page.getByRole("heading", { name: "Esperando você" })).toBeVisible()
    await page.getByRole("button", { name: "Nova sessão" }).last().click()
    await page.getByRole("textbox", { name: "Pasta" }).fill("/home/dev/vitrine")
    await page.getByLabel("Primeira mensagem").fill("Resume")
    await page
      .getByTestId("new-session-file-picker")
      .setInputFiles({ name: "briefing.md", mimeType: "text/markdown", buffer: Buffer.from("# oi") })
    await expect(page.getByRole("list", { name: "Anexos" })).toContainText("briefing.md")
    await page.getByRole("button", { name: "Criar sessão" }).click()
    await expect
      .poll(() => api.posts.at(-1)?.body)
      .toMatchObject({
        prompt: "Resume",
        files: [{ name: "briefing.md", data: Buffer.from("# oi").toString("base64") }],
      })
  })

  test("should pick a folder that already had a session and take its account", async ({ page }) => {
    const api = await mockApi(page)
    await page.goto("/")
    await expect(page.getByRole("heading", { name: "Esperando você" })).toBeVisible()
    await page.getByRole("button", { name: "Nova sessão" }).last().click()
    const known = page.getByRole("list", { name: "Pastas com sessão" })
    await page.getByRole("textbox", { name: "Pasta" }).fill("vitrine")
    await expect(known.getByRole("button")).toHaveCount(1)
    await known.getByRole("button", { name: /^vitrine/ }).click()
    await expect(page.getByRole("textbox", { name: "Pasta" })).toHaveValue("/home/dev/vitrine")
    await expect(page.getByRole("button", { name: "Pessoal" })).toHaveAttribute("aria-pressed", "true")
    await page.getByLabel("Primeira mensagem").fill("Oi")
    await page.getByRole("button", { name: "Criar sessão" }).click()
    expect(api.posts.at(-1)?.body).toMatchObject({ cwd: "/home/dev/vitrine", account: "personal" })
  })

  test("should browse to a folder with no session yet", async ({ page }) => {
    await mockApi(page)
    await page.goto("/")
    await expect(page.getByRole("heading", { name: "Esperando você" })).toBeVisible()
    await page.getByRole("button", { name: "Nova sessão" }).last().click()
    await page.getByRole("button", { name: "Procurar outra pasta" }).click()
    // It starts next to the latest session's folder, /home/dev/work.
    const sub = page.getByRole("list", { name: "Subpastas" })
    await expect(sub.getByRole("button", { name: "loja-bot" })).toBeVisible()
    await page.getByRole("button", { name: "Pasta de cima" }).click()
    await sub.getByRole("button", { name: "templates" }).click()
    await expect(page.getByText("Nenhuma subpasta aqui.")).toBeVisible()
    await page.getByRole("button", { name: "Pasta de cima" }).click()
    await expect(sub.getByRole("button", { name: "templates" })).toBeVisible()
    await page.getByRole("button", { name: "Pasta de cima" }).click()
    await expect(sub.getByRole("button", { name: "Documentos" })).toBeVisible()
    await sub.getByRole("button", { name: "dev" }).click()
    await sub.getByRole("button", { name: "templates" }).click()
    await page.getByRole("button", { name: "Usar esta" }).click()
    await expect(page.getByRole("textbox", { name: "Pasta" })).toHaveValue("/home/dev/templates")
  })

  test("should open straight on the folders with no session yet", async ({ page }) => {
    await mockApi(page, { list: [] })
    await page.goto("/")
    await page.getByRole("button", { name: "Nova sessão" }).last().click()
    await expect(page.getByRole("list", { name: "Subpastas" }).getByRole("button", { name: "dev" })).toBeVisible()
    await expect(page.getByRole("button", { name: "Voltar para as pastas com sessão" })).toHaveCount(0)
  })

  test("should ask for an isolated copy and explain a folder outside git", async ({ page }) => {
    const api = await mockApi(page)
    await page.goto("/")
    await page.getByRole("button", { name: "Nova sessão" }).last().click()
    await page.getByRole("textbox", { name: "Pasta" }).fill("/home/dev/sem-git")
    await page.getByText("Cópia isolada").click()
    await expect(page.getByRole("checkbox", { name: /Cópia isolada/ })).toBeChecked()
    await page.getByLabel("Primeira mensagem").fill("Oi")
    await page.getByRole("button", { name: "Criar sessão" }).click()
    expect(api.posts.at(-1)?.body).toMatchObject({ cwd: "/home/dev/sem-git", isolated: true })
    await expect(page.getByRole("alert")).toContainText("não é um repositório git")
  })

  test("should take the typing without a click on the box", async ({ page }) => {
    await mockApi(page)
    await page.goto("/sessoes/evals")
    const box = page.getByRole("textbox", { name: "Mensagem" })
    await expect(box).toBeFocused()
    await page.getByRole("main").getByText("O que mudou:").click()
    await expect(box).not.toBeFocused()
    await page.keyboard.type("segue")
    await expect(box).toHaveValue("segue")
    const menu = page.locator("[data-sidebar=content]")
    await menu.getByRole("button", { name: /^Contrato do bot pool/ }).click()
    await expect(page).toHaveURL(/\/sessoes\/bot$/)
    await expect(page.getByRole("textbox", { name: "Mensagem" })).toHaveCount(0)
    await menu.getByRole("button", { name: /^Tela de evals/ }).click()
    await expect(box).toBeFocused()
  })

  test("should show attached and read images and open one large", async ({ page }) => {
    await mockApi(page, { conversation: imageRun })
    await page.goto("/sessoes/evals")
    await expect(page.getByRole("button", { name: /^Ampliar imagem/ })).toHaveCount(2)
    await expect(page.getByText("Tarefa em segundo plano terminou")).toBeVisible()
    await page.getByRole("button", { name: "Ampliar imagem 1" }).first().click()
    await expect(page.getByRole("dialog", { name: "Imagem ampliada" }).getByRole("img")).toBeVisible()
  })

  test("should keep a wide table from pushing the conversation sideways", async ({ page }) => {
    const row = "| 1136 | `9f8e7d6c-5b4a-3210-fedc-ba9876543210` | 1.279,82 | Pagamento não recebido | CANCELED |"
    const table = ["| Id | Débito | Valor | Motivo | Status |", "|---|---|---|---|---|", row, row].join("\n")
    await page.setViewportSize({ width: 390, height: 900 })
    await mockApi(page, {
      conversation: [{ kind: "assistant", text: `Os dois:\n\n${table}`, at: NOW.toISOString(), tool: null }],
    })
    await page.goto("/sessoes/evals")
    const list = page.locator("footer").locator("xpath=preceding-sibling::div[1]")
    await expect(page.getByRole("table")).toBeVisible()
    // WebKit on the phone let the list scroll sideways; Chromium does not reproduce it, so pin the rule.
    expect(await list.evaluate((el) => getComputedStyle(el).overflowX)).toBe("hidden")
    const wrap = page.getByRole("table").locator("xpath=..")
    expect(await wrap.evaluate((el) => el.scrollWidth > el.clientWidth)).toBe(true)
  })

  test("should run a ! command in the folder, outside Claude", async ({ page }) => {
    const api = await mockApi(page)
    await page.goto("/sessoes/evals")
    await page.getByLabel("Mensagem").fill("!npm test")
    await expect(page.getByText("Roda direto na pasta da sessão. Ao terminar, o Claude analisa.")).toBeVisible()
    await page.getByLabel("Mensagem").press("Enter")
    await expect
      .poll(() => api.posts.filter((post) => post.url.includes("/commands")))
      .toEqual([{ url: "/api/sessions/evals/commands", body: { command: "npm test" } }])
    await expect(page.getByLabel("Mensagem")).toHaveValue("")
  })

  test("should show a command's output live, update it in place and stop it", async ({ page }) => {
    const running = {
      kind: "command",
      text: "npm test",
      detail: "tick 1\n",
      at: NOW.toISOString(),
      tool: null,
      run: { id: "r1", running: true, exit_code: null, stopped: false },
    }
    const conversation: object[] = [...quoteRun, running]
    const api = await mockApi(page, { conversation })
    const done = { ...running, detail: "tick 1\ntick 2\n", run: { ...running.run, running: false, exit_code: 1 } }
    const evals = sessions.find((s) => s.id === "evals")
    // The stream holds its event until the run is on screen, as a live output would arrive.
    let release = () => {}
    const later = new Promise<void>((resolve) => (release = resolve))
    await page.route("**/api/events", async (route) => {
      await later
      await route.fulfill({
        status: 200,
        contentType: "text/event-stream",
        body: `data: ${JSON.stringify({ session: evals, entry: done })}\n\n`,
      })
    })
    await page.goto("/sessoes/evals")
    const run = page.getByRole("region", { name: "Comando npm test" })
    await expect(run).toContainText("tick 1")
    await run.getByRole("button", { name: "Parar npm test" }).click()
    await expect.poll(() => api.posts.map((post) => post.url)).toContain("/api/sessions/evals/commands/r1/stop")

    // A reload from now on sees the run finished too.
    conversation[conversation.length - 1] = done
    release()
    await expect(run).toContainText("tick 2")
    await expect(run).toContainText("Falhou (código 1)")
    await expect(page.getByRole("region", { name: "Comando npm test" })).toHaveCount(1)
  })

  test("should not show or hide the quote row in the middle of a double click", async ({ page }) => {
    await mockApi(page, { conversation: quoteRun })
    await page.goto("/sessoes/evals")
    const quote = page.getByRole("button", { name: "Citar trecho" })
    const word = await page.getByText("Vou rodar os testes").boundingBox()
    // The row would move the text under the mouse: nothing changes while the button is down.
    await page.mouse.move(word!.x + 12, word!.y + 8)
    await page.mouse.down({ clickCount: 1 })
    await page.mouse.up({ clickCount: 1 })
    await page.mouse.down({ clickCount: 2 })
    await expect(quote).toHaveCount(0)
    await page.mouse.up({ clickCount: 2 })
    await expect(quote).toBeVisible()
    // The first click of the next double click clears the selection: the row stays for that pause.
    await page.mouse.down({ clickCount: 1 })
    await page.mouse.up({ clickCount: 1 })
    await expect(quote).toBeVisible()
    await expect(quote).toHaveCount(0)
  })

  test("should quote a selected passage in the reply", async ({ page }) => {
    const api = await mockApi(page, { conversation: imageRun })
    await page.goto("/sessoes/evals")
    await expect(page.getByRole("button", { name: "Citar trecho" })).toHaveCount(0)
    await page.getByText("Vou rodar os testes").evaluate((node) => {
      const range = document.createRange()
      range.selectNodeContents(node)
      document.getSelection()?.removeAllRanges()
      document.getSelection()?.addRange(range)
    })
    await page.getByRole("button", { name: "Citar trecho" }).click()
    await expect(page.getByLabel("Citação", { exact: true })).toHaveText("Vou rodar os testes e te mostrar a saída.")
    await page.getByLabel("Mensagem").fill("roda só os de webhook")
    await page.getByLabel("Mensagem").press("Enter")
    await expect
      .poll(() => api.posts.find((post) => post.url.endsWith("/messages"))?.body)
      .toMatchObject({ text: "> Vou rodar os testes e te mostrar a saída.\n\nroda só os de webhook" })
    await expect(page.getByLabel("Citação", { exact: true })).toHaveCount(0)
  })

  test("should fold the composer options behind one button", async ({ page }) => {
    await mockApi(page, { list: sessions.map((s) => (s.id === "evals" ? { ...s, permission_mode: "auto" } : s)) })
    await page.goto("/sessoes/evals")
    await expect(page.getByRole("button", { name: "Comandos" })).toHaveCount(0)
    await page.getByRole("button", { name: "Mais opções (modo Auto ativo)" }).click()
    await expect(page.getByRole("button", { name: "Anexar arquivo" })).toBeVisible()
    await expect(page.getByRole("button", { name: "Comandos" })).toBeVisible()
    await page.getByRole("button", { name: "Fechar opções" }).click()
    await expect(page.getByRole("button", { name: "Comandos" })).toHaveCount(0)
  })

  test("should show a session as running while its background task works", async ({ page }) => {
    await mockApi(page, { list: backgroundSessions })
    await page.goto("/")
    await expect(page.getByRole("button", { name: /Limpar branches antigas/ }).first()).toContainText(
      "1 tarefa em segundo plano",
    )
  })

  test("should fold what runs in the background into one line", async ({ page }) => {
    await mockApi(page)
    await page.goto("/sessoes/codex")
    const tasks = page.getByRole("region", { name: "Em segundo plano" })
    await expect(tasks.getByRole("heading")).toHaveText("3 rodando em segundo plano")
    await expect(tasks.getByRole("listitem")).toHaveCount(0)
    await tasks.getByRole("button", { name: "3 rodando em segundo plano" }).click()
    await expect(tasks.getByRole("listitem")).toHaveText([
      /npm run dev na porta 3456\s*41 min/,
      /Roda a suíte de captura com pytest -x\s*6 min/,
      /Revisa o diff do parser do Codex\s*3 min/,
    ])
    await expect(tasks.getByLabel("Subagente")).toHaveCount(1)
    await expect(tasks.getByRole("button")).toHaveCount(1)
    await page.goto("/sessoes/evals")
    await expect(page.getByRole("textbox", { name: "Mensagem" })).toBeVisible()
    await expect(page.getByRole("region", { name: "Em segundo plano" })).toHaveCount(0)
  })

  test("should cut the running turn with Ctrl+Enter and queue with Enter", async ({ page }) => {
    const api = await mockApi(page)
    await page.goto("/sessoes/codex")
    const box = page.getByRole("textbox", { name: "Mensagem" })
    await box.fill("depois disso, roda o lint")
    await box.press("Enter")
    await expect.poll(() => api.posts.filter((p) => p.url.endsWith("/messages")).length).toBe(1)
    await box.fill("para, usa o outro arquivo")
    await box.press("Control+Enter")
    await expect
      .poll(() =>
        api.posts.filter((p) => p.url.endsWith("/messages")).map((p) => Boolean((p.body as { now?: boolean }).now)),
      )
      .toEqual([false, true])
  })

  test("should mark a finished turn as read when it is opened", async ({ page }) => {
    const api = await mockApi(page)
    await page.goto("/sessoes/selo")
    await expect.poll(() => api.posts.map((p) => p.url)).toContain("/api/sessions/selo/seen")
  })

  test("should not mark a pending request as read", async ({ page }) => {
    const api = await mockApi(page)
    await page.goto("/sessoes/webhook")
    await expect(page.getByRole("button", { name: /Permitir/ }).first()).toBeVisible()
    expect(api.posts.map((p) => p.url)).not.toContain("/api/sessions/webhook/seen")
  })

  test("should move a read session out of the waiting column", async ({ page }) => {
    await mockApi(page)
    await page.goto("/")
    const waiting = page.getByRole("region", { name: "Esperando você" })
    const stopped = page.getByRole("region", { name: "Paradas" })
    await expect(stopped).toContainText("Limpar branches antigas")
    await expect(waiting).not.toContainText("Limpar branches antigas")
    await expect(waiting).toContainText("Selo de status no card")
  })

  test("should send the merge go-ahead from the commands menu", async ({ page }) => {
    const api = await mockApi(page)
    await page.goto("/sessoes/evals")
    await expect(page.getByLabel("Andamento")).toBeVisible()
    await expect(page.getByRole("button", { name: "Merge liberado" })).toHaveCount(0)
    await openMore(page)
    await page.getByRole("button", { name: "Comandos" }).click()
    await page.getByRole("menuitem", { name: /Liberar merge/ }).click()
    await expect
      .poll(() => api.posts.filter((p) => p.url.endsWith("/messages")).map((p) => (p.body as { text: string }).text))
      .toEqual([expect.stringMatching(/^Merge liberado: pode fazer/)])
  })

  for (const [state, shown] of [
    ["MERGED", "mergeado"],
    ["CLOSED", "fechado"],
  ] as const) {
    test(`should say a ${state.toLowerCase()} PR is done and offer no go-ahead`, async ({ page }) => {
      const pr = { number: 3639, url: "https://github.com/o/r/pull/3639", state, checks: "pass" }
      await mockApi(page, { changes: { repo: true, branch: "fix/x", files: [], pr } })
      await page.goto("/sessoes/evals")
      const status = page.getByLabel("Andamento")
      await expect(status).toContainText(`PR #3639${shown}`)
      await expect(status).not.toContainText("CI passou")
      await openMore(page)
      await page.getByRole("button", { name: "Comandos" }).click()
      await expect(page.getByRole("menuitem", { name: /Revisar as mudanças/ })).toBeVisible()
      await expect(page.getByRole("menuitem", { name: /Liberar merge/ })).toHaveCount(0)
    })
  }

  test("should show where the work stands and open the PR", async ({ page }) => {
    await mockApi(page)
    await page.goto("/sessoes/evals")
    const status = page.getByLabel("Andamento")
    await expect(status).toContainText("feat/webhook-retry-com-backoff-exponencial")
    await expect(status).toContainText("10 arquivos")
    await expect(status).toContainText("PR #142")
    await expect(status).toContainText("CI rodando")
    await expect(status.getByRole("button")).toHaveCount(0)
    await expect(status.getByRole("link")).toHaveCount(1)
    await expect(status.getByRole("link", { name: "Abrir PR" })).toHaveAttribute(
      "href",
      "https://github.com/exemplo/loja-api/pull/142",
    )
  })

  test("should open work with no PR in VS Code, in the session's folder", async ({ page }) => {
    await mockApi(page, { changes: { ...changes, pr: null } })
    await page.goto("/sessoes/evals")
    await expect(page.getByLabel("Andamento").getByRole("link", { name: "Abrir no VS Code" })).toHaveAttribute(
      "href",
      "vscode://file/home/dev/vitrine",
    )
  })

  test("should open nothing from a merged PR with nothing left", async ({ page }) => {
    const pr = { number: 3639, url: "https://github.com/o/r/pull/3639", state: "MERGED", checks: "pass" }
    await mockApi(page, { changes: { repo: true, branch: "fix/x", files: [], pr } })
    await page.goto("/sessoes/evals")
    await expect(page.getByLabel("Andamento")).toBeVisible()
    await expect(page.getByLabel("Andamento").getByRole("link")).toHaveCount(0)
  })

  for (const [why, changes] of [
    ["nothing changed", { repo: true, branch: "main", files: [], pr: null }],
    ["the folder has no git", { repo: false, branch: null, files: [], pr: null }],
  ] as const) {
    test(`should hide the status when ${why}`, async ({ page }) => {
      await mockApi(page, { changes })
      await page.goto("/sessoes/evals")
      await expect(page.getByRole("textbox", { name: "Mensagem" })).toBeVisible()
      await expect(page.getByLabel("Andamento")).toHaveCount(0)
    })
  }

  test("should flag a running session with no news for a while", async ({ page }) => {
    await mockApi(page, { list: withStalled })
    await page.goto("/")
    const card = page.getByRole("button", { name: "Abrir conversa: Revisar PR #412" })
    await expect(card).toContainText("Sem novidade há 23 min")
    await expect(page.getByRole("button", { name: "Abrir conversa: Captura do Codex" })).not.toContainText(
      "Sem novidade",
    )
    await expect(page.locator("[data-sidebar=menu-button]", { hasText: "Revisar PR #412" })).toContainText(
      "Sem novidade há 23 min",
    )
  })

  test("should find sessions by title, folder or activity, ignoring accents", async ({ page }) => {
    await mockApi(page, { list: withArchived })
    await page.goto("/")
    const search = page.getByRole("searchbox", { name: "Buscar sessões" })
    await search.fill("migracao")
    const results = page.getByRole("region", { name: "Resultados da busca" })
    await expect(results.getByRole("button", { name: /^Abrir conversa/ })).toHaveCount(1)
    await expect(results).toContainText("Migração do banco de pagamentos")
    await search.fill("uptime")
    await expect(results).toContainText("Captura do Codex")
    await search.fill("diff arquivos")
    await expect(results).toContainText("Revisar PR #412")
    await expect(page.getByRole("heading", { name: "Esperando você" })).toHaveCount(0)
  })

  test("should say when the search finds nothing and clear it", async ({ page }) => {
    await mockApi(page)
    await page.goto("/")
    await page.getByRole("searchbox", { name: "Buscar sessões" }).fill("kubernetes")
    await expect(page.getByText("Nenhuma sessão com “kubernetes”")).toBeVisible()
    await expect(page.getByRole("button", { name: "Limpar busca" })).toHaveCount(2)
    await page.getByRole("button", { name: "Limpar busca" }).last().click()
    await expect(page.getByRole("heading", { name: "Esperando você" })).toBeVisible()
  })

  test("should search sessions from the side menu", async ({ page }) => {
    await mockApi(page, { list: withArchived })
    await page.goto("/sessoes/webhook")
    await page.getByRole("searchbox", { name: "Buscar sessão" }).fill("ocr")
    const found = page.getByRole("list", { name: "Resultados da busca" })
    await expect(found.getByRole("listitem")).toHaveCount(1)
    await found.getByRole("button", { name: /Spike de OCR/ }).click()
    await expect(page).toHaveURL(/\/sessoes\/arq-1$/)
  })

  test("should block resuming a session still open in the terminal", async ({ page }) => {
    const api = await mockApi(page)
    await page.goto("/")
    const column = page.getByRole("region", { name: "No terminal" })
    await column.getByRole("button", { name: /^site-institucional / }).click()
    const live = column.getByRole("listitem").filter({ hasText: "Revisão do PR #3612" })
    await expect(live).toContainText("Aberta no terminal")
    await expect(live.getByRole("button", { name: "Retomar" })).toHaveCount(0)
    const closed = column.getByRole("listitem").filter({ hasText: "Fluxo de importação de planilha" })
    await closed.getByRole("button", { name: "Retomar" }).click()
    await expect.poll(() => api.posts).toContainEqual({ url: "/api/sessions/term-old/resume", body: {} })
  })

  test("should reload the open conversation when the app comes back", async ({ page }) => {
    await mockApi(page)
    let loads = 0
    page.on("request", (request) => {
      if (request.url().endsWith("/conversation")) loads++
    })
    await page.goto("/")
    await page.getByRole("button", { name: "Abrir conversa: Webhook de pagamentos" }).click()
    await expect.poll(() => loads).toBeGreaterThan(0)
    await page.waitForLoadState("networkidle")
    // Dev mode runs effects twice, so count from whatever the first open loaded.
    const opened = loads
    await page.evaluate(() => document.dispatchEvent(new Event("visibilitychange")))
    await expect.poll(() => loads).toBeGreaterThan(opened)
  })

  test("should reconnect the live stream after an error response", async ({ page }) => {
    await mockApi(page)
    let attempts = 0
    await page.route("**/api/events", (route) => {
      attempts++
      return route.fulfill({ status: 502, body: "" })
    })
    await page.goto("/")
    await expect.poll(() => attempts, { timeout: 8000 }).toBeGreaterThan(1)
  })

  test("should reconnect a stream that went silent", async ({ page }) => {
    await mockApi(page)
    // mockApi freezes Date.now; the watchdog needs time to pass.
    await page.clock.install({ time: NOW })
    let attempts = 0
    // A connection the phone lost without telling anyone: it never answers and never fails.
    await page.route("**/api/events", () => {
      attempts++
    })
    await page.goto("/")
    await expect.poll(() => attempts).toBe(1)
    await page.clock.fastForward(30_000)
    expect(attempts).toBe(1)
    await page.clock.fastForward(20_000)
    await expect.poll(() => attempts).toBe(2)
  })

  test("should update to the new version after confirming", async ({ page }) => {
    await mockApi(page, { version: versions.nova })
    const updates: string[] = []
    await page.route("**/api/update", (route) => {
      updates.push(route.request().method())
      return route.fulfill({ status: 202, json: { ok: true } })
    })
    await page.goto("/")
    await page.getByRole("button", { name: "Atualizar" }).click()
    const dialog = page.getByRole("alertdialog")
    await expect(dialog).toContainText("Atualizar para a1b2c3d?")
    await dialog.getByRole("button", { name: "Atualizar" }).click()
    await expect(page.getByText("Atualizando…")).toBeVisible()
    await expect(page.getByRole("button", { name: "Atualizar" })).toHaveCount(0)
    expect(updates).toEqual(["POST"])
  })

  test("should stop waiting when the update never starts", async ({ page }) => {
    await mockApi(page, { version: versions.nova })
    await page.route("**/api/update", (route) => route.fulfill({ status: 202, json: { ok: true } }))
    await page.goto("/")
    await page.getByRole("button", { name: "Atualizar" }).click()
    await page.getByRole("alertdialog").getByRole("button", { name: "Atualizar" }).click()
    await expect(page.getByText("Atualizando…")).toBeVisible()
    await page.clock.setFixedTime(new Date(NOW.getTime() + 4 * 60_000))
    await expect(page.getByText("A atualização não começou. Tente de novo.")).toBeVisible({ timeout: 8000 })
    await expect(page.getByRole("button", { name: "Atualizar" })).toBeVisible()
  })

  test("should turn notifications on for this device", async ({ page }) => {
    await stubPush(page, { permission: "default", answer: "granted" })
    const api = await mockApi(page, { pushKey: "BKEY" })
    await page.goto("/")
    await expect(page.getByText("Avise quando uma sessão esperar você")).toBeVisible()
    await page.getByRole("switch", { name: "Notificações" }).click()
    await expect(page.getByText("Ativadas neste aparelho")).toBeVisible()
    expect(api.posts).toContainEqual({
      url: "/api/push/subscribe",
      body: { endpoint: "https://web.push.apple.com/device-1", p256dh: "pk", auth: "au" },
    })
  })

  test("should turn notifications off", async ({ page }) => {
    await stubPush(page, { permission: "granted", subscribed: true })
    const api = await mockApi(page, { pushKey: "BKEY" })
    await page.goto("/")
    await page.getByRole("switch", { name: "Notificações" }).click()
    await expect(page.getByText("Avise quando uma sessão esperar você")).toBeVisible()
    expect(api.posts).toContainEqual({
      url: "/api/push/unsubscribe",
      body: { endpoint: "https://web.push.apple.com/device-1" },
    })
  })

  test("should say where to unblock notifications", async ({ page }) => {
    await stubPush(page, { permission: "denied" })
    await mockApi(page, { pushKey: "BKEY" })
    await page.goto("/")
    await expect(page.getByText("Libere em Ajustes do iPhone, Notificações")).toBeVisible()
    await expect(page.getByRole("switch")).toHaveCount(0)
  })

  test("should point Safari to the Home Screen icon for notifications", async ({ page }) => {
    await page.addInitScript(() => {
      Object.defineProperty(navigator, "userAgent", { value: "Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X)" })
      // @ts-expect-error -- Safari outside the Home Screen app has no PushManager
      delete window.PushManager
    })
    await mockApi(page, { pushKey: "BKEY" })
    await page.goto("/")
    await expect(page.getByText("Adicione à Tela de Início para receber avisos")).toBeVisible()
    await expect(page.getByRole("switch")).toHaveCount(0)
  })

  test("should show no notifications switch without push", async ({ page }) => {
    await stubPush(page, { permission: "default" })
    await mockApi(page)
    await page.goto("/")
    await expect(page.getByRole("heading", { name: "Painel" })).toBeVisible()
    await expect(page.getByText("Notificações")).toHaveCount(0)
  })

  test("should say the cockpit is up to date", async ({ page }) => {
    await mockApi(page, { version: versions.atualizado })
    await page.goto("/")
    await expect(page.getByText("Atualizado")).toBeVisible()
    await expect(page.getByText("df706b9")).toBeVisible()
    await expect(page.getByRole("button", { name: "Atualizar" })).toHaveCount(0)
  })

  test("should not offer a second update while one runs", async ({ page }) => {
    await mockApi(page, { version: versions.atualizando })
    await page.goto("/")
    await expect(page.getByText("Atualizando…")).toBeVisible()
    await expect(page.getByRole("button", { name: "Atualizar" })).toHaveCount(0)
  })

  test("should offer to retry after a failed update", async ({ page }) => {
    await mockApi(page, { version: versions.falhou })
    await page.goto("/")
    await expect(page.getByText("Falhou")).toBeVisible()
    await expect(page.getByText("A versão anterior continua.")).toBeVisible()
    await expect(page.getByRole("button", { name: "Tentar de novo" })).toBeVisible()
  })

  test("should show no version outside the service", async ({ page }) => {
    await mockApi(page)
    await page.goto("/")
    await expect(page.getByRole("heading", { name: "Painel" })).toBeVisible()
    await expect(page.getByText("Atualizado")).toHaveCount(0)
    await expect(page.getByRole("button", { name: "Atualizar" })).toHaveCount(0)
  })

  test("should pin a session to the top of the menu and back", async ({ page }) => {
    const api = await mockApi(page)
    await page.goto("/")
    const menu = page.locator("[data-sidebar=content]")
    const row = menu.getByRole("listitem").filter({ hasText: "Tela de evals" })
    await row.getByRole("button", { name: "Fixar no topo" }).click()
    await expect.poll(() => api.posts).toContainEqual({ url: "/api/sessions/evals/pin", body: { pinned: true } })
    const pinned = menu.getByRole("list", { name: "Fixadas" })
    await expect(pinned).toContainText("Tela de evals")
    // Out of its folder: the session shows once.
    await expect(menu.getByText("Tela de evals: modo escuro")).toHaveCount(1)
    await pinned.getByRole("button", { name: "Desafixar" }).click()
    await expect(menu.getByRole("list", { name: "Fixadas" })).toHaveCount(0)
  })

  test("should archive from the menu row and undo it", async ({ page }) => {
    const api = await mockApi(page)
    await page.goto("/")
    const row = page.locator("[data-sidebar=content]").getByRole("listitem").filter({ hasText: "Tela de evals" })
    await row.hover()
    await row.getByRole("button", { name: "Arquivar" }).click()
    await expect(page.getByText("Sessão arquivada")).toBeVisible()
    await page.getByRole("button", { name: "Desfazer" }).click()
    await expect
      .poll(() => api.posts.filter((p) => p.url.endsWith("/archive")).map((p) => p.body))
      .toEqual([{ archived: true }, { archived: false }])
  })

  test("should keep a session paused here paused", async ({ page }) => {
    const api = await mockApi(page)
    await page.goto("/sessoes/evals")
    await page.getByRole("button", { name: "Pausar sessão" }).click()
    await expect(page.getByRole("button", { name: "Retomar sessão" })).toBeVisible()
    await page.waitForTimeout(300)
    expect(api.posts.map((p) => p.url).filter((u) => /\/(pause|resume)$/.test(u))).toEqual([
      "/api/sessions/evals/pause",
    ])
  })

  test("should delete a session after confirming, warning when it is running", async ({ page }) => {
    const api = await mockApi(page)
    await page.goto("/sessoes/codex")
    await page.getByRole("button", { name: "Mais ações" }).click()
    await page.getByRole("menuitem", { name: "Apagar" }).click()
    await expect(page.getByRole("alertdialog")).toContainText("O que ela está fazendo agora para.")
    await page.getByRole("alertdialog").getByRole("button", { name: "Cancelar" }).click()

    await page.goto("/sessoes/gree")
    await page.getByRole("button", { name: "Mais ações" }).click()
    await page.getByRole("menuitem", { name: "Apagar" }).click()
    const confirm = page.getByRole("alertdialog")
    await expect(confirm).toContainText("Não dá para desfazer")
    await confirm.getByRole("button", { name: "Cancelar" }).click()
    expect(api.posts.filter((p) => p.url === "/api/sessions/gree")).toEqual([])

    await page.getByRole("button", { name: "Mais ações" }).click()
    await page.getByRole("menuitem", { name: "Apagar" }).click()
    await page.getByRole("alertdialog").getByRole("button", { name: "Apagar sessão" }).click()
    await expect(page.getByText("Sessão apagada")).toBeVisible()
    await expect(page).toHaveURL(/\/$/)
    expect(api.posts.filter((p) => p.url === "/api/sessions/gree")).toHaveLength(1)
  })

  test("should drop a session deleted elsewhere", async ({ page }) => {
    await mockApi(page)
    const gree = sessions.find((s) => s.id === "gree")
    // The stream holds the event until the board is on screen, as a delete on another device would.
    let release = () => {}
    const later = new Promise<void>((resolve) => (release = resolve))
    await page.route("**/api/events", async (route) => {
      await later
      await route.fulfill({
        status: 200,
        contentType: "text/event-stream",
        body: `data: ${JSON.stringify({ session: gree, entry: null, removed: true })}\n\n`,
      })
    })
    await page.goto("/")
    const board = page.getByRole("main")
    await expect(board.getByText("Vários aparelhos na mesma rede")).toBeVisible()
    release()
    await expect(board.getByText("Vários aparelhos na mesma rede")).toHaveCount(0)
  })

  test("should keep terminal sessions out of the menu unless open now", async ({ page }) => {
    await mockApi(page, { list: fullBoard })
    await page.goto("/")
    const menu = page.locator("[data-sidebar=content]")
    await expect(menu).toContainText("Cobrança recorrente de dezembro")
    await expect(menu.getByText("Aberta no terminal")).toHaveCount(2)
    await expect(menu).not.toContainText("do terminal")
    const column = page.getByRole("region", { name: "No terminal" })
    // Every folder starts closed: one line each, however busy.
    await expect(column.getByRole("button", { expanded: false })).toHaveCount(10)
    await expect(column.getByRole("listitem")).toHaveCount(0)
    const dev = column.getByRole("button", { name: /^dev / })
    await expect(dev).toHaveAccessibleName(/4 sessões/)
    await dev.click()
    await expect(column.getByRole("listitem")).toHaveCount(4)
    await dev.click()
    await expect(column.getByRole("listitem")).toHaveCount(0)
  })
})

test.describe("marca", () => {
  test("should serve the app icons the manifest lists", async ({ page, request }) => {
    const manifest = await (await request.get("/manifest.webmanifest")).json()
    expect(manifest.theme_color).toBe("#0b0e14")
    expect(manifest.background_color).toBe("#0b0e14")
    expect(manifest.icons.map((icon: { sizes: string }) => icon.sizes)).toEqual(
      expect.arrayContaining(["192x192", "512x512", "180x180"]),
    )
    expect(manifest.icons.some((icon: { purpose?: string }) => icon.purpose === "maskable")).toBe(true)
    for (const icon of manifest.icons) {
      const response = await request.get(icon.src)
      expect(response.status(), icon.src).toBe(200)
      expect(response.headers()["content-type"]).toBe("image/png")
    }
    await mockApi(page)
    await page.goto("/")
    await expect(page.locator('link[rel="icon"]').first()).toHaveAttribute("href", "/icon-32.png?v=2")
    await expect(page.locator('link[rel="apple-touch-icon"]')).toHaveAttribute(
      "href",
      /^data:image\/png;base64,iVBORw0KGgo/,
    )
    await expect(page.locator('meta[name="theme-color"]')).toHaveCount(2)
  })

  test("should paint the browser bar with the theme chosen in the app", async ({ page }) => {
    await page.emulateMedia({ colorScheme: "dark" })
    await page.addInitScript(() => localStorage.setItem("theme", "light"))
    await mockApi(page)
    await page.goto("/")
    await expect(page.locator('meta[name="theme-color"]').first()).toHaveAttribute("content", "#f4f6f9")
  })
})

test.describe("celular", () => {
  test.use({ hasTouch: true, isMobile: true, viewport: { width: 390, height: 844 } })

  // On the phone the box does not take focus back, so nothing else brings the end into view.
  for (const id of ["evals", "codex"])
    test(`should go to the end after sending, read from the top (${id})`, async ({ page }) => {
      await mockApi(page, { conversation: longConversation })
      await page.goto(`/sessoes/${id}`)
      const list = page.locator("footer").locator("xpath=preceding-sibling::div[1]")
      await expect(list.getByText(/./).first()).toBeVisible()
      // Typed, then scrolled up to read something before sending.
      await page.getByLabel("Mensagem").fill("Uma mensagem longa\n".repeat(12))
      await list.evaluate((el) => el.scrollTo({ top: 0 }))
      await list.dispatchEvent("scroll")
      await page.getByRole("button", { name: "Enviar", exact: true }).tap()

      await expect
        .poll(() => list.evaluate((el) => el.scrollHeight - el.scrollTop - el.clientHeight), { timeout: 1000 })
        .toBeLessThan(2)
    })

  test("should keep the create button reachable with a long first message", async ({ page }) => {
    await mockApi(page)
    await page.goto("/")
    await page.getByRole("button", { name: "Nova sessão" }).last().click()
    await page.getByLabel("Primeira mensagem").fill("Uma linha longa sobre o que a sessão deve fazer.\n".repeat(40))
    const box = await page.getByLabel("Primeira mensagem").boundingBox()
    expect(box?.height).toBeLessThanOrEqual(192)
    // The bottom sheet slides in; measure where it rests, not mid-animation.
    await page.getByRole("dialog").evaluate((el) => Promise.all(el.getAnimations().map((a) => a.finished)))
    const dialog = await page.getByRole("dialog").boundingBox()
    expect((dialog?.y ?? 0) + (dialog?.height ?? 0)).toBeLessThanOrEqual(844)
    await page.getByRole("button", { name: "Criar sessão" }).scrollIntoViewIfNeeded()
    await expect(page.getByRole("button", { name: "Criar sessão" })).toBeInViewport()
  })

  test("should open the PR but not VS Code from the phone", async ({ page }) => {
    await mockApi(page, { changes: { ...changes, pr: null } })
    await page.goto("/sessoes/evals")
    await expect(page.getByLabel("Andamento")).toBeVisible()
    await expect(page.getByRole("link", { name: "Abrir no VS Code" })).toBeHidden()
    await mockApi(page)
    await page.goto("/sessoes/evals")
    await expect(page.getByRole("link", { name: "Abrir PR" })).toBeVisible()
  })

  async function drag(page: Page, from: number, to: number, on = "header") {
    await page.evaluate(
      ([x0, x1, selector]) => {
        const target = document.querySelector(selector) as HTMLElement
        const touch = (x: number) => new Touch({ identifier: 1, target, clientX: x, clientY: 400 })
        const fire = (type: string, x: number) =>
          target.dispatchEvent(
            new TouchEvent(type, {
              bubbles: true,
              cancelable: true,
              touches: type === "touchend" ? [] : [touch(x)],
              changedTouches: [touch(x)],
            }),
          )
        fire("touchstart", x0)
        const step = x1 > x0 ? 20 : -20
        for (let x = x0; step > 0 ? x <= x1 : x >= x1; x += step) fire("touchmove", x)
        fire("touchend", x1)
      },
      [from, to, on] as const,
    )
  }

  test("should go back home when dragging right from the middle of the screen", async ({ page }) => {
    await mockApi(page)
    await page.goto("/sessoes/evals")
    await expect(page.getByRole("textbox", { name: "Mensagem" })).toBeVisible()
    await drag(page, 100, 360)
    await expect(page).toHaveURL("/")
  })

  test("should stay when the drag is short or goes left", async ({ page }) => {
    await mockApi(page)
    await page.goto("/sessoes/evals")
    await expect(page.getByRole("textbox", { name: "Mensagem" })).toBeVisible()
    await drag(page, 100, 150)
    await drag(page, 300, 20)
    await page.waitForTimeout(400)
    await expect(page).toHaveURL("/sessoes/evals")
  })

  test("should leave a drag on the message box to the text", async ({ page }) => {
    await mockApi(page)
    await page.goto("/sessoes/evals")
    await expect(page.getByRole("textbox", { name: "Mensagem" })).toBeVisible()
    await drag(page, 100, 360, "textarea")
    await page.waitForTimeout(400)
    await expect(page).toHaveURL("/sessoes/evals")
  })

  test("should not scroll sideways with long verdicts on the board", async ({ page }) => {
    await mockApi(page)
    await page.goto("/")
    await expect(page.getByText("Falta: o product-design")).toBeVisible()
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390)
  })

  test("should not zoom like a web page", async ({ page }) => {
    await mockApi(page)
    await page.goto("/")
    await expect(page.locator('meta[name="viewport"]')).toHaveAttribute("content", /maximum-scale=1, user-scalable=no/)
  })

  test("should give every control a finger-sized target", async ({ page }) => {
    await mockApi(page)
    await page.goto("/")
    await page.getByRole("button", { name: "Nova sessão" }).first().click()
    // The dialog opens with a 95% zoom-in: measure after it settles.
    await page.waitForTimeout(400)
    const small = await page.evaluate(() =>
      [...document.querySelectorAll("button, a[data-slot=button], input")]
        .filter((el) => !el.matches("[role=switch], [data-hit-area=own], [hidden], [type=hidden], [aria-hidden=true]"))
        .map((el) => ({ r: el.getBoundingClientRect(), name: el.outerHTML.slice(0, 120) }))
        .filter(({ r }) => r.width > 0 && (r.width < 44 || r.height < 44))
        .map(({ r, name }) => `${Math.round(r.width)}x${Math.round(r.height)} ${name}`),
    )
    expect(small).toEqual([])
  })
})
