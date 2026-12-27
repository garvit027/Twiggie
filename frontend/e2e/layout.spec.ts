import { randomUUID } from "node:crypto";
import { expect, test } from "@playwright/test";

for (const [width, height] of [
  [1440, 900],
  [1024, 768],
  [390, 844],
] as const) {
  test(`ordering and judge layouts at ${width}px`, async ({
    browser,
  }, info) => {
    test.setTimeout(90000);
    const page = await browser.newPage({
      viewport: { width, height },
      reducedMotion: "reduce",
    });
    page.setDefaultTimeout(7000);
    try {
      const snap = async (name: string) => {
        await page.evaluate(() => document.fonts.ready);
        await page
          .locator(".skeleton:visible")
          .first()
          .waitFor({ state: "hidden" });
        const overflow = await page.evaluate(() =>
          Array.from(
            document.querySelectorAll(
              "html,main,.modal,.page,.order-row,.review-item,.composer,.judge-bar,.form,.cart,.top,.rail,.activity,.tools",
            ),
          )
            .filter(
              (el) => el.clientWidth && el.scrollWidth > el.clientWidth + 2,
            )
            .map((el) => [
              el.className || el.nodeName,
              el.scrollWidth,
              el.clientWidth,
            ]),
        );
        expect.soft(overflow, name).toEqual([]);
        if (process.env.LAYOUT_CAPTURE)
          await page.screenshot({
            path: info.outputPath(width + "-" + name + ".png"),
            animations: "disabled",
          });
      };
      const go = async (path: string, selector: string, name: string) => {
        await page.goto(path);
        await page.locator(selector).first().waitFor();
        await snap(name);
      };
      const button = (name: string) =>
        page.getByRole("button", { name, exact: true });
      await go("/status", ".text-2xl", "status");
      await go("/login", "#password", "login");
      await go("/signup", "#password", "signup");
      await page.getByLabel("Email").fill(randomUUID() + "@example.com");
      await page.locator("#password").fill(randomUUID());
      await button("Create account").click();
      await page.getByText("Vegetarian", { exact: true }).click();
      await snap("onboarding");
      await page
        .getByRole("combobox", { name: "City" })
        .selectOption("Bengaluru");
      await page.getByLabel("Delivery address").fill("Sample address");
      await page.getByLabel("Budget (₹)").fill("700");
      await button("Start exploring").click();
      await page.locator(".composer").waitFor();
      await snap("home");
      await go("/profile", "input[name=address]", "profile");
      await go("/groups", "select", "groups");
      await page
        .getByRole("combobox", { name: "Restaurant" })
        .selectOption("R001");
      await button("Start group order").click();
      await button("Add Jeera Rice").waitFor();
      await snap("group");
      await go("/judges", ".tools li", "connect");
      await go(
        "/judges/evaluation",
        ".evaluation h2, .evaluation tbody",
        "evaluation",
      );
      await go("/explore", ".browse-grid .food-card", "explore");
      await go("/restaurant/R002", ".browse-grid .food-card", "restaurant");
      await go("/orders", ".orders h3", "empty");
      await page.goto("/");
      await page.getByPlaceholder("Ask Genie…").fill("Show dishes");
      await button("Send").click();
      await page.locator(".activity").first().waitFor();
      await page.locator(".food-card").first().waitFor();
      await snap("chat");
      await page
        .locator(".food-card")
        .filter({ hasText: "Masala Dosa" })
        .first()
        .getByRole("button", { name: "Add", exact: true })
        .click();
      await page.getByText("Added to your cart").waitFor();
      if (width === 390) await button("Open cart").click();
      await page
        .locator(".cart:visible, [role=dialog]:visible")
        .getByText("Masala Dosa")
        .first()
        .waitFor();
      await snap("cart");
      if (width === 390)
        await expect(page.getByText("Added to your cart")).toHaveCount(0);
      await button("Preview order").click({ trial: true, timeout: 1200 });
      await button("Preview order").click();
      await button("Confirm order").waitFor();
      await snap("review");
      await button("Confirm order").click();
      await page
        .getByRole("dialog")
        .getByRole("link", { name: "View order" })
        .click();
      await page.locator(".review-item").waitFor();
      await snap("receipt");
      await page.getByRole("link", { name: "All orders" }).click();
      await page.locator(".order-row").first().waitFor();
      await snap("orders");
    } finally {
      await page.close();
    }
  });
}
