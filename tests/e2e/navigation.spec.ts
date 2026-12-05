import { expect, test } from "@playwright/test";

test("home renders and labels demonstration data", async ({ page }) => {
  await page.goto("/");
  await expect(page.getByText("Dados fictícios para demonstração")).toBeVisible();
  await expect(page.getByRole("textbox", { name: "Pesquise" })).toBeVisible();
});

test("clinic search opens the sector and patient registration", async ({ page }) => {
  await page.goto("/");
  await page.getByRole("textbox", { name: "Pesquise" }).fill("clínica");
  await page.getByRole("button", { name: "Buscar", exact: true }).click();
  await page.getByRole("button", { name: "Abrir Clínica →", exact: true }).click();

  await expect(page.getByRole("heading", { name: "Clínica", exact: true })).toBeVisible();
  await page.getByRole("button", { name: "Cadastro de Pacientes", exact: true }).first().click();

  await expect(page.getByRole("heading", { name: "Cadastro de Pacientes", exact: true })).toBeVisible();
});

test("laboratory search opens the sector and orders/exams", async ({ page }) => {
  await page.goto("/");
  await page.getByRole("textbox", { name: "Pesquise" }).fill("laboratório");
  await page.getByRole("button", { name: "Buscar", exact: true }).click();
  await page.getByRole("button", { name: "Abrir Laboratório →", exact: true }).click();

  await expect(page.getByRole("heading", { name: "Laboratório", exact: true })).toBeVisible();
  await page.getByRole("button", { name: "Pedidos e Exames", exact: true }).first().click();

  await expect(page.getByRole("heading", { name: "Pedidos e Exames — Laboratório" })).toBeVisible();
});
