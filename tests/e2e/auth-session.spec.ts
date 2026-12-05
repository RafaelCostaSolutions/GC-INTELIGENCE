import { expect, test, type Page } from "@playwright/test";

const API = "**/api/v1";

function tokenResponse(accessToken: string) {
  return {
    access_token: accessToken,
    token_type: "bearer",
    expires_in: 900,
    user: {
      id: 1,
      hospital_id: 1,
      name: "Gestor E2E",
      email: "gestor@example.test",
      role: "gestor",
      active: true,
    },
  };
}

async function mockLoginFlow(page: Page) {
  await page.route(`${API}/auth/refresh`, route =>
    route.fulfill({
      status: 401,
      contentType: "application/json",
      body: JSON.stringify({ code: "UNAUTHORIZED", message: "Refresh token ausente" }),
    }),
  );
  await page.route(`${API}/auth/login`, route =>
    route.fulfill({
      status: 200,
      contentType: "application/json",
      headers: {
        "Set-Cookie":
          "gc_refresh_token=initial-refresh; HttpOnly; Path=/api/v1/auth; SameSite=Lax",
      },
      body: JSON.stringify(tokenResponse("initial-access")),
    }),
  );
  await page.route(`${API}/me/preferences/profile`, route =>
    route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({ key: "profile", value: { historySaving: true } }),
    }),
  );
  await page.route(`${API}/alerts/states`, route =>
    route.fulfill({ status: 200, contentType: "application/json", body: "[]" }),
  );
  await page.route(`${API}/patients`, route =>
    route.fulfill({ status: 200, contentType: "application/json", body: "[]" }),
  );
}

async function signIn(page: Page) {
  await mockLoginFlow(page);
  await page.goto("/");
  await page.getByLabel("E-mail").fill("gestor@example.test");
  await page.getByLabel("Senha").fill("senha-e2e");
  await page.getByRole("button", { name: "Entrar" }).click();
  await expect(page.getByRole("button", { name: "Sair" })).toBeVisible();
}

test("login stores only the access token in memory and receives an HttpOnly refresh cookie", async ({
  page,
}) => {
  await signIn(page);

  const cookie = (await page.context().cookies()).find(item => item.name === "gc_refresh_token");
  expect(cookie?.httpOnly).toBe(true);
  expect(cookie?.path).toBe("/api/v1/auth");

  const browserStorage = await page.evaluate(() => ({
    local: Object.keys(localStorage),
    session: Object.keys(sessionStorage),
  }));
  expect(browserStorage.local).not.toContain("gc.refresh_token");
  expect(browserStorage.session).not.toContain("gc.refresh_token");
});

test("a 401 triggers one cookie-based refresh and retries the original request", async ({
  page,
}) => {
  let refreshCalls = 0;
  let patientCalls = 0;
  let retriedAuthorization: string | undefined;

  await page.route(`${API}/auth/refresh`, route => {
    refreshCalls += 1;
    if (refreshCalls === 1) {
      return route.fulfill({
        status: 401,
        contentType: "application/json",
        body: JSON.stringify({ code: "UNAUTHORIZED", message: "Refresh token ausente" }),
      });
    }
    return route.fulfill({
      status: 200,
      contentType: "application/json",
      headers: {
        "Set-Cookie":
          "gc_refresh_token=rotated-refresh; HttpOnly; Path=/api/v1/auth; SameSite=Lax",
      },
      body: JSON.stringify(tokenResponse("renewed-access")),
    });
  });

  await page.route(`${API}/auth/login`, route =>
    route.fulfill({
      status: 200,
      contentType: "application/json",
      headers: {
        "Set-Cookie":
          "gc_refresh_token=initial-refresh; HttpOnly; Path=/api/v1/auth; SameSite=Lax",
      },
      body: JSON.stringify(tokenResponse("initial-access")),
    }),
  );
  await page.route(`${API}/me/preferences/profile`, route =>
    route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({ key: "profile", value: { historySaving: true } }),
    }),
  );
  await page.route(`${API}/alerts/states`, route =>
    route.fulfill({ status: 200, contentType: "application/json", body: "[]" }),
  );
  await page.route(`${API}/patients`, route => {
    patientCalls += 1;
    if (patientCalls === 1) {
      return route.fulfill({
        status: 401,
        contentType: "application/json",
        body: JSON.stringify({ code: "UNAUTHORIZED", message: "Access token expirado" }),
      });
    }
    retriedAuthorization = route.request().headers()["authorization"];
    return route.fulfill({ status: 200, contentType: "application/json", body: "[]" });
  });

  await page.goto("/");
  await page.getByLabel("E-mail").fill("gestor@example.test");
  await page.getByLabel("Senha").fill("senha-e2e");
  await page.getByRole("button", { name: "Entrar" }).click();

  await expect(page.getByRole("button", { name: "Sair" })).toBeVisible();
  await expect.poll(() => patientCalls).toBe(2);
  expect(refreshCalls).toBe(2); // initial session probe + automatic renewal
  expect(retriedAuthorization).toBe("Bearer renewed-access");

  const cookie = (await page.context().cookies()).find(item => item.name === "gc_refresh_token");
  expect(cookie?.value).toBe("rotated-refresh");
  expect(cookie?.httpOnly).toBe(true);
});

test("logout sends the HttpOnly cookie and clears the local session", async ({ page }) => {
  let logoutCookie: string | undefined;
  await signIn(page);

  await page.route(`${API}/auth/logout`, route => {
    logoutCookie = route.request().headers()["cookie"];
    return route.fulfill({
      status: 200,
      contentType: "application/json",
      headers: {
        "Set-Cookie":
          "gc_refresh_token=; HttpOnly; Path=/api/v1/auth; SameSite=Lax; Max-Age=0",
      },
      body: JSON.stringify({ message: "Sessão encerrada" }),
    });
  });

  await page.getByRole("button", { name: "Sair" }).click();
  await expect(page.getByRole("heading", { name: "Entrar na plataforma" })).toBeVisible();
  expect(logoutCookie).toContain("gc_refresh_token=initial-refresh");
  expect((await page.context().cookies()).some(item => item.name === "gc_refresh_token")).toBe(
    false,
  );
});

test("an expired or revoked refresh cookie returns the user to login", async ({ page }) => {
  await page.context().addCookies([
    {
      name: "gc_refresh_token",
      value: "revoked-refresh",
      url: "http://127.0.0.1:4173/api/v1/auth",
      httpOnly: true,
      sameSite: "Lax",
    },
  ]);
  await page.route(`${API}/auth/refresh`, route =>
    route.fulfill({
      status: 401,
      contentType: "application/json",
      body: JSON.stringify({ code: "UNAUTHORIZED", message: "Refresh token inválido" }),
    }),
  );

  await page.goto("/");
  await expect(page.getByRole("heading", { name: "Entrar na plataforma" })).toBeVisible();
  await expect(page.getByRole("button", { name: "Sair" })).toHaveCount(0);
});
