import { randomUUID } from "node:crypto";
import { readFile } from "node:fs/promises";
import { expect, test, type Page } from "@playwright/test";
import { sampleReport } from "./evaluation.fixture";

// The HTTP fixture uses a disposable database schema and a synthetic menu.
// Each browser context still creates its own identity through the account UI.
async function signup(page: Page, budget = 900) {
  const email = randomUUID() + "@example.com";
  const password = randomUUID();
  await page.goto("/");
  await expect(page).toHaveURL("/login");
  await page.getByRole("link", { name: "Create account" }).click();
  await expect(page).toHaveURL("/signup");
  await expect(
    page.getByRole("heading", { name: "Create account" }),
  ).toBeVisible();
  await page.getByLabel("Email").fill(email);
  await page.getByLabel("Password", { exact: true }).fill(password);
  await page.getByRole("button", { name: "Create account" }).click();
  await expect(page).toHaveURL("/onboarding");
  await page.getByText("Vegetarian", { exact: true }).click();
  await page.getByRole("button", { name: "Peanut", exact: true }).click();
  await page.getByRole("combobox", { name: "City" }).selectOption("Bengaluru");
  await page.getByLabel("Delivery address").fill("Test address");
  await page.getByLabel("Budget (₹)").fill(String(budget));
  await page.getByRole("button", { name: "Start exploring" }).click();
  await expect(page).toHaveURL("/");
  return { email, password };
}

function addDish(page: Page, name: string) {
  return page
    .locator(".food-card")
    .filter({ hasText: name })
    .getByRole("button", { name: "Add", exact: true })
    .click();
}

async function orders(page: Page) {
  const response = await page.request.get("/api/orders");
  expect(response.ok()).toBeTruthy();
  return response.json();
}

test("onboards, updates preferences, signs out and restores the same account", async ({
  page,
}) => {
  const { email, password } = await signup(page);
  await expect(page.getByText("Local mode", { exact: true })).toBeVisible();
  await page.getByRole("link", { name: "Profile" }).click();
  await expect(page.getByLabel("Email")).toHaveValue(email);
  await page.getByLabel("Delivery address").fill("Updated test address");
  await page.getByLabel("Budget (₹)").fill("1000");
  await page.getByRole("button", { name: "Save changes" }).click();
  await expect(page.getByText("Preferences saved")).toBeVisible();
  await page.getByRole("button", { name: "Log out" }).click();
  await expect(page).toHaveURL("/login");
  await page.goto("/orders");
  await expect(page).toHaveURL("/login");

  await page.getByLabel("Email").fill(email);
  const passwordField = page.getByLabel("Password", { exact: true });
  await passwordField.fill(randomUUID());
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page.getByRole("alert")).toContainText(
    "Email or password is incorrect",
  );
  await passwordField.fill(password);
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page).toHaveURL("/");
  await page.goto("/profile");
  await expect(page.getByLabel("Budget (₹)")).toHaveValue("1000");
  await expect(page.getByLabel("Delivery address")).toHaveValue(
    "Updated test address",
  );
  await expect(
    page.getByRole("button", { name: "Peanut", exact: true }),
  ).toHaveAttribute("aria-pressed", "true");
});

test("filters real menu results, opens a restaurant and handles a failed cart mutation", async ({
  page,
}) => {
  await signup(page);
  await page.getByRole("link", { name: "Explore", exact: true }).click();
  const grid = page.locator(".browse-grid .food-card");
  await expect(grid).toHaveCount(4);
  await page.getByRole("button", { name: "North Indian", exact: true }).click();
  await expect(grid).toHaveCount(3);
  await page.getByRole("button", { name: "Filters" }).click();
  await page.getByLabel("Minimum rating").selectOption("4.5");
  await expect(grid).toHaveCount(2);
  const search = page.getByRole("searchbox", {
    name: "Search dishes or restaurants",
  });
  await search.fill("Dosa");
  await expect(
    page.getByRole("heading", { name: "No dishes found" }),
  ).toBeVisible();
  await page.getByRole("button", { name: "Clear filters" }).click();
  await search.fill("Test Kitchen");
  await page.getByRole("button", { name: /^Restaurants/ }).click();
  await expect(page.locator(".browse-shop")).toHaveCount(1);
  await page.getByRole("link", { name: /Test Kitchen/ }).click();
  await expect(page).toHaveURL("/restaurant/R001");
  await page.getByRole("searchbox", { name: "Search this menu" }).fill("Jeera");
  await expect(grid).toHaveCount(1);

  await page.route(
    "**/api/commerce/add_to_cart",
    (route) =>
      route.fulfill({
        status: 503,
        json: { detail: "Cart service unavailable." },
      }),
    { times: 1 },
  );
  await addDish(page, "Jeera Rice");
  await expect(page.getByRole("alert")).toContainText(
    "Cart service unavailable.",
  );
  const cart = await page.request.post("/api/commerce/view_cart", {
    headers: { "X-Twiggy": "web" },
    data: {},
  });
  expect((await cart.json()).items).toEqual([]);
  await addDish(page, "Jeera Rice");
  await expect(page.getByText("Added to your cart")).toBeVisible();
});

test("streams real MCP recommendations, edits the cart, confirms and cancels a simulated order", async ({
  page,
}) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await signup(page);
  // Hold the connection open before the first frame, then use the real chat endpoint.
  let release!: () => void;
  const ready = new Promise<void>((resolve) => {
    release = resolve;
  });
  await page.route(
    "**/api/chat",
    async (route) => {
      await ready;
      await route.continue();
    },
    { times: 1 },
  );
  await page.getByPlaceholder("Ask Genie…").fill("Show dishes");
  const stream = page.waitForResponse("**/api/chat");
  await page.getByRole("button", { name: "Send", exact: true }).click();
  const timer = page.getByRole("timer", { name: "Elapsed time" });
  try {
    await expect(timer).toHaveText(/^00:0[1-9]$/);
    await expect(page.locator(".activity")).toHaveCount(0);
  } finally {
    release();
  }
  expect((await stream).headers()["content-type"]).toContain(
    "text/event-stream",
  );
  await page.getByText(/Execution trace/).click();
  await expect(timer).toHaveCount(0);
  await expect(page.locator(".activity")).toContainText("recommend_dishes");
  await addDish(page, "Rajma Rice");
  const cart = page.locator(".cart");
  await cart.getByRole("button", { name: "Increase Rajma Rice" }).click();
  await expect(cart).toContainText("₹420");
  await page.reload();
  await expect(cart).toContainText("₹420");
  await cart.getByRole("button", { name: "Preview order" }).click();
  const dialog = page.getByRole("dialog");
  await expect(dialog).toContainText("Test address");
  await expect(dialog).toContainText("Rajma Rice");
  await expect(dialog).toContainText("₹420");
  expect(await orders(page)).toEqual([]);
  await dialog
    .getByRole("button", { name: "Confirm order", exact: true })
    .click();
  await dialog.getByRole("link", { name: "View order" }).click();
  expect(await orders(page)).toMatchObject([
    { status: "placed", total_paise: 42000 },
  ]);
  await page.getByRole("button", { name: "Cancel order", exact: true }).click();
  await page
    .getByRole("dialog")
    .getByRole("button", { name: /cancel order/i })
    .click();
  await expect
    .poll(() => orders(page))
    .toMatchObject([{ status: "cancelled" }]);
});

test("a high-value cart requires a separate second approval", async ({
  page,
}) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await signup(page, 3000);
  const cart = await page.request.post("/api/commerce/add_to_cart", {
    headers: { "X-Twiggy": "web" },
    data: { dish_id: "D0001", quantity: 10 },
  });
  expect(await cart.json()).toMatchObject({ ok: true, total_paise: 210000 });
  await page.reload();
  await page
    .locator(".cart")
    .getByRole("button", { name: "Preview order" })
    .click();
  const review = page.getByRole("dialog", { name: "Order review" });
  await expect(review).toContainText("₹2,100");
  await review
    .getByRole("button", { name: "Confirm order", exact: true })
    .click();
  const second = review.getByRole("button", {
    name: "Confirm high-value order",
  });
  await expect(second).toBeVisible();
  expect(await orders(page)).toEqual([]);
  await second.click();
  await expect(
    review.getByRole("heading", { name: "Order placed" }),
  ).toBeVisible();
  expect(await orders(page)).toMatchObject([
    { status: "placed", total_paise: 210000 },
  ]);
});

test("mobile checkout opens a cart sheet with no horizontal overflow", async ({
  page,
}) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await signup(page);
  await page.getByRole("link", { name: "Explore", exact: true }).click();
  await addDish(page, "Masala Dosa");
  await expect(page.getByText("Added to your cart")).toBeVisible();
  await page.goto("/");
  await page.getByRole("button", { name: "Open cart" }).click();
  const sheet = page.getByRole("dialog");
  await expect(sheet).toContainText("Masala Dosa");
  await sheet.getByRole("button", { name: "Increase Masala Dosa" }).click();
  await expect(sheet).toContainText("₹360");
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(
    390,
  );
  await sheet.getByRole("button", { name: "Remove Masala Dosa" }).click();
  await expect(sheet).toContainText("Nothing in here yet");
  await page.keyboard.press("Escape");
  await expect(sheet).not.toBeVisible();
  await expect(page.getByPlaceholder("Ask Genie…")).toBeVisible();
});

test("keeps the active chat limit on a card edit and declines checkout", async ({
  page,
}) => {
  await signup(page);
  await page.getByRole("button", { name: "Under ₹300" }).click();
  await expect(page.locator(".activity")).toContainText("recommend_dishes");
  await addDish(page, "Rajma Rice");
  const cart = page.locator(".cart");
  await expect(cart).toContainText("Within ₹299 budget");
  await cart.getByRole("button", { name: "Increase Rajma Rice" }).click();
  await expect(page.getByRole("alert")).toContainText("budget");
  await expect(cart).toContainText("₹210");
  await cart.getByRole("button", { name: "Preview order" }).click();
  await page.getByRole("button", { name: "Cancel checkout" }).click();
  await expect(page.getByRole("dialog")).not.toBeVisible();
  expect(await orders(page)).toEqual([]);
  await page.getByRole("button", { name: "New chat" }).click();
  await expect(page.locator(".suggestions")).toBeVisible();
  await page.locator(".history button").first().click();
  await expect(page.locator(".messages")).toContainText("Checkout stopped");
});

test("tablet navigation shows integration examples and the missing report state", async ({
  page,
}) => {
  await page.route("**/api/evaluation", (route) =>
    route.fulfill({ contentType: "application/json", body: "null" }),
  );
  await page.setViewportSize({ width: 820, height: 920 });
  await signup(page);
  await page.getByRole("button", { name: "Open navigation" }).click();
  await expect(
    page.getByRole("link", { name: /MCP Connect|Evaluation/ }),
  ).toHaveCount(0);
  await page.goto("/judges");
  await expect(
    page.getByRole("navigation", { name: "Judge tools" }),
  ).toBeVisible();
  await expect(page.getByRole("button", { name: "New chat" })).toHaveCount(0);
  await expect(
    page.getByRole("heading", { name: "Connect to Twiggy" }),
  ).toBeVisible();
  await expect(page.locator(".tools")).toContainText("place_order");
  await expect(page.locator(".tools li")).toHaveCount(12);
  await page.setViewportSize({ width: 390, height: 844 });
  const fits = () =>
    page.locator(".connect").evaluate((el) => el.scrollWidth <= el.clientWidth);
  expect(await fits()).toBe(true);
  await expect(page.locator(".snippet").last()).toContainText(
    "/api/eval/token",
  );
  await page.getByRole("button", { name: "Client JSON" }).click();
  await expect(page.locator(".snippet").last()).toContainText(
    "<YOUR_TEST_TOKEN>",
  );
  expect(await fits()).toBe(true);
  await page.setViewportSize({ width: 820, height: 920 });
  await page.getByRole("link", { name: "Evaluation" }).click();
  await expect(page).toHaveURL("/judges/evaluation");
  await expect(
    page.getByRole("heading", { name: "No evaluation results yet" }),
  ).toBeVisible();
});

test("serves the latest available evaluation through the signed-in report API", async ({
  page,
}) => {
  const report = await readFile("../evals/reports/latest.json", "utf8").then(
    (data) => JSON.parse(data),
    (error) => {
      if (error.code === "ENOENT") return null;
      throw error;
    },
  );
  await signup(page);
  const result = page.waitForResponse("**/api/evaluation");
  await page.goto("/evaluation");
  expect(await (await result).json()).toEqual(report);
  if (!report) {
    await expect(
      page.getByRole("heading", { name: "No evaluation results yet" }),
    ).toBeVisible();
    return;
  }
  await expect(
    page.getByText(`rev ${report.revision.slice(0, 7)}`),
  ).toBeVisible();
  await expect(page.getByRole("rowheader")).toHaveCount(
    report.metrics.executed,
  );
  await page
    .getByRole("combobox", { name: "Filter cases" })
    .selectOption("failed");
  await expect(page.getByRole("rowheader")).toHaveCount(report.metrics.failed);
});

test("shows evaluation failures and filters violations on a phone", async ({
  page,
}) => {
  await signup(page);
  await page.route("**/api/evaluation", (route) =>
    route.fulfill({ json: sampleReport }),
  );
  await page.setViewportSize({ width: 390, height: 860 });
  await page.goto("/evaluation");
  await expect(page.getByText("Mock provider")).toBeVisible();
  await expect(
    page.getByText("Constraint violations · 1 of 4 (25%)"),
  ).toBeVisible();
  await expect(page.getByRole("rowheader")).toHaveCount(4);
  await page
    .getByRole("combobox", { name: "Filter cases" })
    .selectOption("violations");
  await expect(page.getByRole("rowheader")).toHaveText("#2");
  await expect(
    page.getByText("Constraint violation", { exact: true }),
  ).toBeVisible();
  expect(
    await page
      .locator("main")
      .evaluate((el) => el.scrollWidth <= el.clientWidth),
  ).toBe(true);
});

test("streams live order stages, survives refresh and learns only after delivery", async ({
  page,
}) => {
  test.setTimeout(45000);
  const connected = page.waitForResponse("**/api/orders/events");
  await signup(page);
  expect((await connected).headers()["content-type"]).toContain(
    "text/event-stream",
  );
  await expect(page.locator(".suggestions h2")).toContainText("lunch");
  await addDish(page, "Rajma Rice");
  await page
    .locator(".cart")
    .getByRole("button", { name: "Preview order" })
    .click();
  const review = page.getByRole("dialog");
  await review
    .getByRole("button", { name: "Confirm order", exact: true })
    .click();
  await review.getByRole("link", { name: "View order" }).click();
  const timeline = page.locator(".timeline");
  await expect(timeline).toContainText("accepted", { timeout: 8000 });
  await expect(page.getByRole("status")).toContainText("accepted");
  await expect(timeline.locator("li")).toHaveCount(2);
  await page.getByRole("link", { name: "Genie", exact: true }).click();
  const live = page.getByRole("region", { name: "Order updates" });
  await expect(live).toContainText("preparing", { timeout: 8000 });
  await page.reload();
  await expect(live).toContainText("preparing");
  await page.setViewportSize({ width: 390, height: 844 });
  await expect(live).toContainText("out for delivery", { timeout: 8000 });
  const notice = page.locator(".notice");
  await expect(notice).toContainText("out for delivery");
  const banner = await notice.boundingBox();
  const composer = await page.locator(".composer").boundingBox();
  expect(banner!.y + banner!.height).toBeLessThan(composer!.y);
  await expect(live).toContainText("delivered", { timeout: 8000 });
  await live.getByRole("link").click();
  await expect(timeline.locator("li")).toHaveCount(5);
  await page.getByRole("link", { name: "All orders" }).click();
  await expect(page.locator(".order-row .ordered-dishes")).toHaveText(
    "1 × Rajma Rice",
  );
  await page.getByText("From your 1 delivery").click();
  await expect(page.locator(".my-meals")).toContainText("Rajma Rice");
  await page.getByRole("button", { name: "Review my usual" }).click();
  await expect(review).toContainText("Rajma Rice");
  await expect(review).toContainText("₹210");
  await review.getByRole("button", { name: "Cancel checkout" }).click();
  await expect(review).not.toBeVisible();
  expect(await orders(page)).toHaveLength(1);
});

test("one-use invite survives signup and only the host can confirm a shared basket", async ({
  page,
  browser,
}) => {
  await signup(page);
  await page.getByRole("link", { name: "Group orders" }).click();
  await page.getByRole("combobox", { name: "Restaurant" }).selectOption("R001");
  await page.getByRole("button", { name: "Start group order" }).click();
  await page.getByRole("button", { name: "Add Rajma Rice" }).click();
  await expect(page.locator(".group-bill")).toContainText("₹210");
  await page.getByRole("button", { name: "Create invite" }).click();
  const invitation = await page.getByLabel("Invite link").inputValue();
  const guest = await browser.newPage({
    viewport: { width: 390, height: 844 },
  });
  try {
    await guest.goto(invitation);
    await guest.getByRole("link", { name: "Create account" }).click();
    await expect(
      guest.getByRole("heading", { name: "Create account" }),
    ).toBeVisible();
    await guest.getByLabel("Email").fill(randomUUID() + "@example.com");
    await guest.getByLabel("Password", { exact: true }).fill(randomUUID());
    await guest.getByRole("button", { name: "Create account" }).click();
    await guest.getByText("Vegetarian", { exact: true }).click();
    await guest
      .getByRole("combobox", { name: "City" })
      .selectOption("Bengaluru");
    await guest.getByLabel("Delivery address").fill("Test address");
    await guest.getByLabel("Budget (₹)").fill("500");
    await guest.getByRole("button", { name: "Start exploring" }).click();
    await guest
      .getByRole("button", { name: "Join group", exact: true })
      .click();
    await expect(guest.locator(".group-bill")).toContainText("Host");
    expect(guest.url().includes("#join=")).toBe(false);
    await guest.getByRole("button", { name: "Add Chana Masala" }).click();
    await expect(guest.locator(".group-bill")).toContainText("₹500");
    expect(
      await guest.evaluate(() => document.documentElement.scrollWidth),
    ).toBe(390);
    await expect(
      guest.getByRole("button", { name: "Review group order" }),
    ).toHaveCount(0);
    await expect(page.locator(".group-bill")).toContainText("Guest 1", {
      timeout: 6500,
    });
    await page.getByRole("button", { name: "Review group order" }).click();
    const dialog = page.getByRole("dialog", { name: "Order review" });
    await expect(dialog).toContainText("Simulated group checkout");
    await expect(dialog).toContainText("₹500");
    expect(await orders(page)).toEqual([]);
    await dialog
      .getByRole("button", { name: "Confirm order", exact: true })
      .click();
    await expect(dialog).toContainText("Order placed");
    expect(await orders(page)).toMatchObject([{ total_paise: 50000 }]);
    expect(await orders(guest)).toEqual([]);
  } finally {
    await guest.close();
  }
});

test("order card and receipt agree on the dish and quantity", async ({
  page,
}) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await signup(page);
  const name = "Dal Makhani (Combo)";
  await page.route("**/api/orders", (route) =>
    route.fulfill({
      json: [
        {
          order_id: randomUUID(),
          restaurant_name: "Test kitchen",
          city: "Bengaluru",
          status: "delivered",
          created_at: new Date().toISOString(),
          total_paise: 68600,
          events: [],
          items: [{ dish_id: "D0001", name, quantity: 2, price_paise: 34300 }],
        },
      ],
    }),
  );
  await page.goto("/orders");
  const row = page.locator(".order-row");
  await expect(row).toContainText("2 × " + name);
  await expect(row.locator(".ordered-dishes + .order-source")).toHaveText(
    "From Test kitchen",
  );
  const photo = page.getByRole("img", {
    name: "Illustrative image for " + name,
  });
  await expect(row.locator(".food-image")).toBeVisible();
  const position = await photo
    .locator("span")
    .evaluate((el) => el.style.backgroundPosition);
  await row.click();
  await expect(page.locator(".order-title")).toHaveText(name);
  await expect(page.locator(".order-title + .order-source")).toHaveText(
    "From Test kitchen",
  );
  await expect(page.locator(".review-item")).toContainText("2 × " + name);
  await expect(photo.locator("span")).toHaveCSS(
    "background-position",
    position,
  );
});

test("judge links survive sign-in and stay out of customer navigation", async ({
  page,
}) => {
  const { email, password } = await signup(page);
  await expect(
    page.getByRole("link", { name: /MCP Connect|Evaluation/ }),
  ).toHaveCount(0);
  await page.goto("/profile");
  await page.getByRole("button", { name: "Log out" }).click();
  await expect(page).toHaveURL("/login");
  await page.goto("/evaluation");
  await expect(page).toHaveURL("/login#/judges/evaluation");
  await page.getByLabel("Email").fill(email);
  await page.getByLabel("Password", { exact: true }).fill(password);
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page).toHaveURL("/judges/evaluation");
  await page.getByRole("link", { name: "MCP Connect" }).click();
  await expect(page).toHaveURL("/judges");
  await page.getByRole("link", { name: "Back to Twiggy Genie" }).click();
  await expect(page).toHaveURL("/");
  await expect(
    page.getByRole("navigation", { name: "Judge tools" }),
  ).toHaveCount(0);
});
