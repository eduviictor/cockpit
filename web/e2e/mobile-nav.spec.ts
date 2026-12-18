import { expect, test } from "@playwright/test"

import { fullBoard, mockApi, sessions, usage } from "./fixtures"

const tabs = ["/", "/sessoes", "/uso", "/ajustes"]

test.describe("navegação no celular", () => {
  test.use({ hasTouch: true, isMobile: true, viewport: { width: 390, height: 844 } })

  for (const route of tabs)
    test(`should show the tab bar and no side menu toggle at ${route}`, async ({ page }) => {
      await mockApi(page)
      await page.goto(route)
      const bar = page.getByRole("navigation", { name: "Navegação" })
      await expect(bar).toBeVisible()
      await expect(page.getByRole("button", { name: "Toggle Sidebar" })).toHaveCount(0)
      const box = await bar.boundingBox()
      expect((box?.y ?? 0) + (box?.height ?? 0)).toBeCloseTo(844, 0)
    })

  test("should hide the tab bar inside a conversation", async ({ page }) => {
    await mockApi(page)
    await page.goto("/sessoes/evals")
    await expect(page.getByRole("heading", { level: 1, name: "Tela de evals: modo escuro" })).toBeVisible()
    await expect(page.getByRole("navigation", { name: "Navegação" })).toHaveCount(0)
  })

  test("should take each tab to its route", async ({ page }) => {
    await mockApi(page)
    await page.goto("/")
    const bar = page.getByRole("navigation", { name: "Navegação" })
    for (const [name, url, title] of [
      ["Sessões", /\/sessoes$/, "Sessões"],
      ["Uso", /\/uso$/, "Uso"],
      ["Ajustes", /\/ajustes$/, "Ajustes"],
      ["Painel", /\/$/, "Cockpit"],
    ] as const) {
      await bar.getByRole("link", { name }).click()
      await expect(page).toHaveURL(url)
      await expect(page.getByRole("heading", { level: 1, name: title })).toBeVisible()
      await expect(bar.getByRole("link", { name })).toHaveAttribute("aria-current", "page")
    }
  })

  test("should badge the Painel tab with the number waiting for you", async ({ page }) => {
    await mockApi(page)
    await page.goto("/")
    const waiting = (await page.getByRole("region", { name: "Resumo" }).locator("p").nth(1).textContent()) ?? ""
    const tab = page.getByRole("navigation", { name: "Navegação" }).getByRole("link", { name: /^Painel/ })
    await expect(tab).toHaveAccessibleName(`Painel, ${waiting} esperando você`)
    expect(Number(waiting)).toBeGreaterThan(0)
  })

  test("should show the first session on the first screen of the Painel", async ({ page }) => {
    await mockApi(page, { usage })
    await page.goto("/")
    await expect(page.getByRole("link", { name: /Pessoal.*5h.*sem\./ })).toHaveAttribute("href", "/uso")
    const card = await page.getByRole("article").first().boundingBox()
    const bar = await page.getByRole("navigation", { name: "Navegação" }).boundingBox()
    expect((card?.y ?? 844) + 100).toBeLessThan(bar?.y ?? 0)
  })

  test("should jump to a section from its number and hide the empty ones", async ({ page }) => {
    await mockApi(page, { list: fullBoard })
    await page.goto("/")
    await page.getByRole("button", { name: "Ir para Paradas" }).tap()
    await expect(page.getByRole("heading", { name: "Paradas" })).toBeInViewport()
    await mockApi(page, { list: sessions.filter((s) => s.id === "codex") })
    await page.reload()
    await expect(page.getByRole("heading", { name: "Rodando" })).toBeVisible()
    await expect(page.getByRole("heading", { name: "Esperando você" })).toBeHidden()
    await expect(page.getByRole("button", { name: "Ir para Esperando você" })).toHaveCount(0)
  })

  test("should open a new session from the plus in the middle", async ({ page }) => {
    await mockApi(page)
    await page.goto("/sessoes")
    await page.getByRole("navigation", { name: "Navegação" }).getByRole("button", { name: "Nova sessão" }).tap()
    await expect(page.getByRole("dialog")).toBeVisible()
  })

  test("should leave the header button to the PC and title the Painel with the brand alone", async ({ page }) => {
    await mockApi(page)
    await page.goto("/")
    await expect(page.getByRole("main").getByRole("button", { name: "Nova sessão" })).toBeHidden()
    await expect(page.getByRole("heading", { level: 1 })).toHaveAccessibleName("Cockpit")
  })

  test("should show usage and settings on their own screens", async ({ page }) => {
    await mockApi(page)
    await page.goto("/ajustes")
    await expect(page.getByRole("main").getByRole("button", { name: /tema/i }).first()).toBeVisible()
    await page.goto("/uso")
    await expect(page.getByRole("heading", { level: 1, name: "Uso" })).toBeVisible()
  })

  test("should filter sessions by state and by search", async ({ page }) => {
    await mockApi(page)
    await page.goto("/sessoes")
    const rows = page.getByRole("button", { name: /^Abrir conversa:/ })
    await expect(rows.first()).toBeVisible()
    const all = await rows.count()
    await page.getByRole("button", { name: "Esperando", exact: true }).tap()
    const waiting = await rows.count()
    expect(waiting).toBeGreaterThan(0)
    expect(waiting).toBeLessThan(all)
    await page.getByRole("button", { name: "Todas", exact: true }).tap()
    await page.getByRole("searchbox", { name: "Buscar sessões" }).fill("webhook")
    await expect(rows).toHaveCount(1)
    await expect(rows.first()).toContainText("Webhook de pagamentos")
  })

  test("should reveal Pausar and Arquivar by dragging a row, and archive with an undo", async ({ page }) => {
    await mockApi(page)
    await page.goto("/sessoes")
    const row = page.getByRole("button", { name: "Abrir conversa: Webhook de pagamentos" })
    await expect(page.getByRole("button", { name: "Arquivar", exact: true })).toBeHidden()
    const box = (await row.boundingBox())!
    const y = box.y + box.height / 2
    await page.mouse.move(box.x + box.width - 20, y)
    await page.mouse.down()
    await page.mouse.move(box.x + box.width - 120, y, { steps: 6 })
    await page.mouse.move(box.x + box.width - 200, y, { steps: 6 })
    await page.mouse.up()
    await expect(page).toHaveURL(/\/sessoes$/)
    await expect(page.getByRole("button", { name: "Pausar", exact: true })).toBeVisible()
    await page.getByRole("button", { name: "Arquivar", exact: true }).tap()
    await expect(row).toHaveCount(0)
    await page.getByRole("button", { name: "Desfazer" }).tap()
    await expect(row).toHaveCount(1)
  })
})

test.describe("PC", () => {
  test.use({ viewport: { width: 1440, height: 900 } })

  test("should keep the side menu and no tab bar at 1440", async ({ page }) => {
    await mockApi(page)
    await page.goto("/")
    await expect(page.locator("[data-sidebar=sidebar]")).toBeVisible()
    await expect(page.getByRole("navigation", { name: "Navegação" })).toBeHidden()
    // one way to start a session on the PC: the menu's button, not a second one on the board
    await expect(
      page.getByRole("navigation", { name: "Menu" }).getByRole("button", { name: "Nova sessão" }),
    ).toBeVisible()
    await expect(page.getByRole("main").getByRole("button", { name: "Nova sessão" })).toHaveCount(0)
    await expect(page.getByRole("region", { name: "Resumo" })).toBeVisible()
  })

  for (const route of ["/sessoes", "/uso", "/ajustes"])
    test(`should render ${route} with the menu and without the sessions column`, async ({ page }) => {
      await mockApi(page)
      await page.goto(route)
      await expect(page.getByRole("navigation", { name: "Menu" })).toBeVisible()
      // the sessions column lives only where the content is sessions: the board and a conversation
      await expect(page.locator("[data-sidebar=sidebar]")).toBeHidden()
      await expect(page.getByRole("navigation", { name: "Navegação" })).toBeHidden()
    })
})
