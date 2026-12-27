import { expect, test } from "@playwright/test";

test("reports live FastAPI and PostgreSQL health through the Vite proxy", async ({
  page,
  request,
}) => {
  await page.goto("/status");
  await expect(
    page.getByRole("heading", { name: "All systems operational" }),
  ).toBeVisible();
  await expect(page.getByText("Healthy", { exact: true })).toBeVisible();
  await expect(page.getByText("Connected", { exact: true })).toBeVisible();

  const refresh = page.waitForResponse((response) =>
    response.url().endsWith("/health/ready"),
  );
  await page.getByRole("button", { name: "Refresh" }).click();
  expect(await (await refresh).json()).toEqual({ status: "ready" });
  const spec = await request.get("/openapi.json");
  expect((await spec.json()).paths).toHaveProperty("/health/ready");
});

test("a narrow-screen user can retry a failed check and reach the real database", async ({
  page,
}) => {
  await page.setViewportSize({ width: 320, height: 720 });
  await page.route(
    "**/health/ready",
    (route) =>
      route.fulfill({
        status: 503,
        json: { status: "unavailable" },
      }),
    { times: 1 },
  );
  await page.goto("/status");
  await expect(page.getByText("Database unavailable")).toBeVisible();
  await page.getByRole("switch").click();
  await expect(page.getByRole("switch")).not.toBeChecked();
  await page.getByRole("button", { name: "Refresh" }).click();
  await expect(page.getByText("All systems operational")).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(
    320,
  );
});
