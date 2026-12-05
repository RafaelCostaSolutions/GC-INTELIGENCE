import { expect, test, type Page } from "@playwright/test";

async function signIn(page: Page) {
  await page.route("**/api/v1/auth/refresh", route => route.fulfill({ status: 401, contentType: "application/json", body: JSON.stringify({ code: "UNAUTHORIZED", message: "Refresh token ausente" }) }));
  await page.route("**/api/v1/auth/login", route => route.fulfill({
    status: 200,
    contentType: "application/json",
    headers: { "Set-Cookie": "gc_refresh_token=e2e-refresh-token; HttpOnly; Path=/api/v1/auth; SameSite=Lax" },
    body: JSON.stringify({
      access_token: "e2e-access-token",
      token_type: "bearer",
      expires_in: 900,
      user: { id: 1, hospital_id: 1, name: "Gestor E2E", email: "gestor@example.test", role: "gestor", active: true },
    }),
  }));
  await page.route("**/api/v1/me/preferences/profile", route => route.fulfill({
    status: 200, contentType: "application/json", body: JSON.stringify({ key: "profile", value: { historySaving: true } }),
  }));
  await page.route("**/api/v1/alerts/states", route => route.fulfill({
    status: 200, contentType: "application/json", body: "[]",
  }));
  await page.route("**/api/v1/patients", route => route.fulfill({
    status: 200, contentType: "application/json", body: "[]",
  }));

  await page.goto("/");
  await page.getByLabel("E-mail").fill("gestor@example.test");
  await page.getByLabel("Senha").fill("senha-e2e");
  await page.getByRole("button", { name: "Entrar" }).click();
  const refreshCookie = (await page.context().cookies()).find(cookie => cookie.name === "gc_refresh_token");
  expect(refreshCookie?.httpOnly).toBe(true);
  await expect(page.getByText("Dados fictícios para demonstração")).toBeVisible();
}

test("login and home render with demonstration data clearly labeled", async ({ page }) => {
  await signIn(page);
  await expect(page.getByRole("textbox", { name: "Pesquise" })).toBeVisible();
});

test("clinic search opens the sector and patient registration", async ({ page }) => {
  await signIn(page);
  await page.getByRole("textbox", { name: "Pesquise" }).fill("clínica");
  await page.getByRole("button", { name: "Buscar", exact: true }).click();
  await page.getByRole("button", { name: "Abrir Clínica →", exact: true }).click();

  await expect(page.getByRole("heading", { name: "Clínica", exact: true })).toBeVisible();
  await page.getByRole("button", { name: "Cadastro de Pacientes", exact: true }).first().click();

  await expect(page.getByRole("heading", { name: "Cadastro de Pacientes", exact: true }).first()).toBeVisible();
});

test("laboratory search opens the sector and orders/exams", async ({ page }) => {
  await signIn(page);
  await page.getByRole("textbox", { name: "Pesquise" }).fill("laboratório");
  await page.getByRole("button", { name: "Buscar", exact: true }).click();
  await page.getByRole("button", { name: "Abrir Laboratório →", exact: true }).click();

  await expect(page.getByRole("heading", { name: "Laboratório", exact: true })).toBeVisible();
  await page.getByRole("button", { name: "Pedidos e Exames", exact: true }).first().click();

  await expect(page.getByRole("heading", { name: "Pedidos e Exames — Laboratório" })).toBeVisible();
});
