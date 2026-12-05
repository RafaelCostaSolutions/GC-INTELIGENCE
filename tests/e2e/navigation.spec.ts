import { expect, test } from "@playwright/test";

test("home renders and labels demonstration data", async ({ page }) => {
  await page.goto("/");
  await expect(page.getByText("Dados fictícios para demonstração")).toBeVisible();
  await expect(page.getByRole("textbox", { name: "Pesquise" })).toBeVisible();
});

test("clinic navigation opens patient registration", async ({ page }) => {
  await page.goto("/");
  await page.getByRole("button", { name: "Clínica", exact: true }).last().click();

  await expect(page.getByRole("heading", { name: "Clínica", exact: true })).toBeVisible();
  await page.getByRole("button", { name: "Cadastro de Pacientes", exact: true }).first().click();

  await expect(page.getByRole("heading", { name: "Cadastro de Pacientes", exact: true })).toBeVisible();
});

test("laboratory navigation opens orders and exams", async ({ page }) => {
  await page.goto("/");
  await page.getByRole("button", { name: "Laboratório", exact: true }).last().click();

  await expect(page.getByRole("heading", { name: "Laboratório", exact: true })).toBeVisible();
  await page.getByRole("button", { name: "Pedidos e Exames", exact: true }).first().click();

  await expect(page.getByRole("heading", { name: "Pedidos e Exames — Laboratório" })).toBeVisible();
});
