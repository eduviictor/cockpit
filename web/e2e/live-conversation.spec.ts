import { expect, test } from "@playwright/test"

import { liveStream, longConversation, mockApi, parallelRun } from "./fixtures"

test.describe("live conversation", () => {
  test("should show the message as it is written and replace it when it is done", async ({ page }) => {
    await mockApi(page, { conversation: parallelRun.slice(0, 1) })
    const stream = await liveStream(page)
    await page.goto("/sessoes/codex")
    const status = page.getByLabel("Trabalhando")
    await expect(status).toContainText("Pensando…")

    await stream.text("", true)
    await stream.text("Medindo **as vo")
    await expect(page.getByText("Medindo **as vo")).toBeVisible()
    await expect(status).toContainText("Escrevendo…")
    await stream.text("zes** agora.")
    await expect(page.locator("strong", { hasText: "as vozes" })).toBeVisible()

    await stream.entry({ kind: "assistant", text: "Medindo **as vozes** agora." })
    await expect(status).not.toContainText("Escrevendo…")
    await expect(page.locator("strong", { hasText: "as vozes" })).toHaveCount(1)
  })

  test("should time the tool still running and give each result to its own tool", async ({ page }) => {
    await mockApi(page, { conversation: parallelRun })
    const stream = await liveStream(page)
    await page.goto("/sessoes/codex")
    const measure = page.getByRole("button", { name: /^Medir as vozes/ })
    const log = page.getByRole("button", { name: /^Olhar o log/ })
    await expect(measure).toContainText("9m 30s")
    await expect(log).not.toContainText("Rodando há")
    await expect(page.getByRole("button", { name: "Mandar o comando ao segundo plano" })).toBeVisible()
    await log.click()
    await expect(page.getByText("log sem erro")).toBeVisible()

    await stream.entry({ kind: "tool_result", text: "vozes iguais", tool_use_id: "t1" })
    await expect(measure).not.toContainText("Rodando há")
    await expect(page.getByLabel("Trabalhando")).toContainText("Pensando…")
    await measure.click()
    await expect(page.getByText("vozes iguais")).toBeVisible()
  })

  test("should follow the text at the end and let go when the reader scrolls up", async ({ page }) => {
    await mockApi(page, { conversation: longConversation })
    const stream = await liveStream(page)
    await page.goto("/sessoes/codex")
    await stream.text("Começo\n\n", true)
    const text = page.getByText("Começo")
    const list = page.locator("div.overflow-y-auto", { has: text }).last()
    const left = () => list.evaluate((el) => el.scrollHeight - el.scrollTop - el.clientHeight)
    const grow = async () => {
      for (let i = 0; i < 10; i++) await stream.text(`linha ${i}\n\n`)
    }
    await grow()
    await expect.poll(left).toBeLessThan(2)

    await list.hover()
    await page.mouse.wheel(0, -30)
    await expect.poll(left).toBeGreaterThan(20)
    const before = await left()
    await grow()
    expect(await left()).toBeGreaterThan(before + 100)
  })

  test("should show a sent message before the server answers and take it back on failure", async ({ page }) => {
    await mockApi(page)
    let answer = () => {}
    const held = new Promise<void>((resolve) => (answer = resolve))
    await page.route("**/api/sessions/evals/messages", async (route) => {
      await held
      await route.fulfill({ status: 502, body: "" })
    })
    await page.goto("/sessoes/evals")
    const box = page.getByRole("textbox", { name: "Mensagem" })
    await box.fill("roda de novo")
    await page.getByRole("button", { name: "Enviar" }).click()
    await expect(page.locator("p", { hasText: "roda de novo" })).toBeVisible()
    answer()
    await expect(box).toHaveValue("roda de novo")
    await expect(page.locator("p", { hasText: "roda de novo" })).toHaveCount(0)
  })

  test("should keep what arrives while the conversation loads", async ({ page }) => {
    await mockApi(page)
    const stream = await liveStream(page)
    let load = () => {}
    const loading = new Promise<void>((resolve) => (load = resolve))
    let asked = () => {}
    const request = new Promise<void>((resolve) => (asked = resolve))
    await page.route("**/api/sessions/codex/conversation", async (route) => {
      asked()
      await loading
      await route.fulfill({ json: parallelRun })
    })
    await page.goto("/sessoes/codex")
    await request
    await stream.entry(parallelRun[3])
    await stream.entry({ kind: "assistant", text: "Chegou no meio da carga." })
    load()
    await expect(page.getByText("Chegou no meio da carga.")).toHaveCount(1)
    await expect(page.getByRole("button", { name: /^Medir as vozes|^Olhar o log/ })).toHaveCount(2)
  })
})
