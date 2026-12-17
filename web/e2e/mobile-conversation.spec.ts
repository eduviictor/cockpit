import { expect, type Locator, test } from "@playwright/test"

import { fullBoard, mockApi, sessions } from "./fixtures"

async function bottomEdge(locator: Locator) {
  const box = await locator.boundingBox()
  return (box?.y ?? 0) + (box?.height ?? 0)
}

test.describe("conversa no celular", () => {
  test.use({ hasTouch: true, isMobile: true, viewport: { width: 390, height: 844 } })

  test("should go back to the board from the Painel button", async ({ page }) => {
    await mockApi(page)
    await page.goto("/sessoes/webhook")
    await page.getByRole("link", { name: "Voltar ao painel" }).tap()
    await expect(page).toHaveURL(/\/$/)
  })

  test("should pin the message box to the bottom of the screen", async ({ page }) => {
    await mockApi(page)
    await page.goto("/sessoes/codex")
    const box = page.getByLabel("Mensagem")
    await expect(box).toBeVisible()
    expect(await bottomEdge(box)).toBeGreaterThan(844 - 90)
    expect(await bottomEdge(box)).toBeLessThanOrEqual(844)
  })

  test("should open the session menu as a sheet anchored to the bottom", async ({ page }) => {
    await mockApi(page)
    await page.goto("/sessoes/webhook")
    await page.getByRole("button", { name: "Mais ações" }).tap()
    const sheet = page.getByRole("dialog")
    await expect(sheet.getByRole("button", { name: "Arquivar" })).toBeVisible()
    await expect.poll(() => bottomEdge(sheet)).toBe(844)
    await expect(sheet.getByRole("radiogroup", { name: "Modo" })).toBeVisible()
    await expect(sheet.getByRole("radiogroup", { name: "Modelo" })).toBeVisible()
  })

  test("should change the model from the segmented choice in the menu", async ({ page }) => {
    const api = await mockApi(page)
    await page.goto("/sessoes/webhook")
    await page.getByRole("button", { name: "Mais ações" }).tap()
    await page.getByRole("radio", { name: "Sonnet" }).tap()
    await expect
      .poll(() => api.posts.filter((p) => p.url.endsWith("/model")).map((p) => p.body))
      .toEqual([{ model: "sonnet" }])
  })

  test("should not resend the model already chosen", async ({ page }) => {
    const api = await mockApi(page)
    await page.goto("/sessoes/webhook")
    await page.getByRole("button", { name: "Mais ações" }).tap()
    const current = page.getByRole("radiogroup", { name: "Modelo" }).getByRole("radio", { checked: true })
    await current.tap()
    await page.getByRole("radiogroup", { name: "Modo" }).getByRole("radio", { checked: true }).tap()
    await page.waitForTimeout(300)
    expect(api.posts.filter((p) => /\/(model|mode)$/.test(p.url))).toEqual([])
  })

  test("should change the effort from the menu and say what the mode does", async ({ page }) => {
    const api = await mockApi(page)
    await page.goto("/sessoes/evals")
    await page.getByRole("button", { name: "Mais ações" }).tap()
    await expect(page.getByText("Pergunta antes de editar ou rodar comandos")).toBeVisible()
    await page.getByRole("radiogroup", { name: "Esforço" }).getByRole("radio", { name: "Extra alto" }).tap()
    await expect
      .poll(() => api.posts.filter((p) => p.url.endsWith("/effort")).map((p) => p.body))
      .toEqual([{ effort: "xhigh" }])
  })

  test("should keep only what goes with the message behind the plus", async ({ page }) => {
    await mockApi(page, { list: sessions.map((s) => (s.id === "evals" ? { ...s, permission_mode: "auto" } : s)) })
    await page.goto("/sessoes/evals")
    await expect(page.getByRole("button", { name: "Mais ações (modo Auto ativo)" })).toBeVisible()
    await page.getByRole("button", { name: "Mais opções", exact: true }).tap()
    const attach = await page.getByRole("button", { name: "Anexar arquivo" }).boundingBox()
    const commands = await page.getByRole("button", { name: "Comandos" }).boundingBox()
    expect(commands?.y).toBe(attach?.y)
    await expect(page.getByRole("button", { name: /^(Modo|Modelo|Esforço)/ })).toHaveCount(0)
  })

  test("should not repeat the running action in the status line", async ({ page }) => {
    await mockApi(page)
    await page.goto("/sessoes/codex")
    await expect(page.getByLabel("Trabalhando")).toHaveText(/^Trabalhando\s*1m 12s/)
  })

  test("should pin from the sheet and list it first in Sessões", async ({ page }) => {
    const api = await mockApi(page)
    await page.goto("/sessoes/webhook")
    await page.getByRole("button", { name: "Mais ações" }).tap()
    await page.getByRole("button", { name: "Fixar no topo" }).tap()
    await expect.poll(() => api.posts).toContainEqual({ url: "/api/sessions/webhook/pin", body: { pinned: true } })
    await mockApi(page, { list: sessions.map((s) => (s.id === "webhook" ? { ...s, pinned: true } : s)) })
    await page.goto("/sessoes")
    const first = page.getByRole("main").getByRole("region").first()
    await expect(first).toHaveAccessibleName("Fixadas")
    await expect(first).toContainText("Webhook de pagamentos")
  })

  test("should archive from the sheet", async ({ page }) => {
    const api = await mockApi(page)
    await page.goto("/sessoes/webhook")
    await page.getByRole("button", { name: "Mais ações" }).tap()
    await page.getByRole("button", { name: "Arquivar" }).tap()
    await expect(page.getByText("Sessão arquivada")).toBeVisible()
    expect(api.posts.filter((p) => p.url.endsWith("/archive")).map((p) => p.body)).toEqual([{ archived: true }])
  })

  test("should open the new session form as a sheet anchored to the bottom", async ({ page }) => {
    await mockApi(page)
    await page.goto("/")
    await page.getByRole("button", { name: "Nova sessão" }).last().tap()
    const sheet = page.getByRole("dialog", { name: "Nova sessão" })
    await expect(sheet.getByRole("button", { name: "Criar sessão" })).toBeVisible()
    await expect.poll(() => bottomEdge(sheet)).toBe(844)
  })

  test("should open the new session form without the keyboard, on whole folder rows", async ({ page }) => {
    await mockApi(page, { list: fullBoard })
    await page.goto("/")
    await page.getByRole("button", { name: "Nova sessão" }).last().tap()
    const sheet = page.getByRole("dialog", { name: "Nova sessão" })
    await expect(sheet).toBeFocused()
    const path = sheet.getByRole("textbox", { name: "Pasta" })
    await expect(path).toHaveAttribute("autocapitalize", "none")
    const list = sheet.getByRole("list", { name: "Pastas com sessão" })
    const [frame, fourth] = await Promise.all([
      list.locator("..").boundingBox(),
      list.getByRole("listitem").nth(3).boundingBox(),
    ])
    expect((fourth?.y ?? 0) + (fourth?.height ?? 0)).toBeCloseTo((frame?.y ?? 0) + (frame?.height ?? 0), 0)
    expect((await path.boundingBox())?.y ?? 0).toBeGreaterThan(await bottomEdge(list.locator("..")))
  })

  test("should float the permission request above the message box", async ({ page }) => {
    await mockApi(page)
    await page.goto("/sessoes/bot")
    await expect(page.getByText("Comando perigoso. Quer mesmo permitir?")).toBeVisible()
    const box = await page.getByLabel("Mensagem").boundingBox()
    const allow = await page.getByRole("button", { name: "Permitir", exact: true }).boundingBox()
    expect(box).not.toBeNull()
    expect((allow?.y ?? 0) + (allow?.height ?? 0)).toBeLessThanOrEqual(box?.y ?? 0)
  })
})

test.describe("conversa no PC", () => {
  test.use({ viewport: { width: 1440, height: 900 } })

  test("should keep the menu as a dropdown and the request in place of the box", async ({ page }) => {
    await mockApi(page)
    await page.goto("/sessoes/webhook")
    await expect(page.getByRole("link", { name: "Voltar ao painel" })).toBeHidden()
    await page.getByRole("button", { name: "Mais ações" }).click()
    await expect(page.getByRole("menuitem", { name: "Arquivar" })).toBeVisible()
    await page.keyboard.press("Escape")
    await page.goto("/sessoes/bot")
    await expect(page.getByText("Comando perigoso. Quer mesmo permitir?")).toBeVisible()
    await expect(page.getByLabel("Mensagem")).toBeHidden()
  })

  test("should keep the new session form as a centered dialog", async ({ page }) => {
    await mockApi(page)
    await page.goto("/")
    await page.getByRole("button", { name: "Nova sessão" }).last().click()
    const sheet = page.getByRole("dialog", { name: "Nova sessão" })
    await expect(sheet).toBeVisible()
    expect(await bottomEdge(sheet)).toBeLessThan(900)
  })
})
