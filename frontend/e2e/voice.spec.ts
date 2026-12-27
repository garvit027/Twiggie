import { randomUUID } from "node:crypto";
import { expect, test } from "@playwright/test";

test("dictation during an active preview needs an explicit send, then only the completed reply is spoken", async ({
  page,
}) => {
  // Only the browser audio engines are controlled. Use real auth, checkout, SSE and MCP.
  await page.addInitScript(() => {
    class Dictation {
      onstart!: () => void;
      onend!: () => void;
      onresult!: (event: unknown) => void;
      start() {
        this.onstart();
        this.result(false);
      }
      result(isFinal: boolean) {
        this.onresult({
          results: [{ isFinal, 0: { transcript: "Confirm order" } }],
        });
      }
      stop() {
        this.result(true);
        this.onend();
      }
      abort() {
        this.onend();
      }
    }
    Object.defineProperties(window, {
      SpeechRecognition: { value: Dictation },
      SpeechSynthesisUtterance: {
        value: class {
          text: string;
          constructor(text: string) {
            this.text = text;
          }
        },
      },
      speechSynthesis: {
        value: {
          speak({ text }: { text: string }) {
            document.body.dataset.read = text;
          },
          cancel() {
            delete document.body.dataset.read;
          },
        },
      },
    });
  });
  const headers = { "X-Twiggy": "web" };
  const email = randomUUID() + "@example.com";
  const signup = await page.request.post("/api/auth/signup", {
    headers,
    data: { email, password: randomUUID() },
  });
  expect(signup.ok()).toBeTruthy();
  const save = await page.request.put("/api/me", {
    headers,
    data: {
      email,
      address: "Test address",
      city: "Bengaluru",
      diet: "veg",
      allergens: [],
      budget: 900,
    },
  });
  expect(save.ok()).toBeTruthy();
  const add = await page.request.post("/api/commerce/add_to_cart", {
    headers,
    data: { dish_id: "D0001", quantity: 1 },
  });
  expect(await add.json()).toMatchObject({ ok: true });
  await page.goto("/");
  await page.getByRole("button", { name: "Preview order" }).click();
  await expect(page.getByRole("dialog")).toContainText("Review your order");
  await page.reload();
  await expect(page.getByRole("log")).toContainText("Confirm order");
  const requests: string[] = [];
  page.on("request", (request) => {
    if (request.url().endsWith("/api/chat"))
      requests.push(request.postDataJSON().message);
  });

  const draft = page.getByLabel("Message Genie");
  const output = page.getByRole("button", { name: "Read Genie replies aloud" });
  await expect(output).toHaveAttribute("aria-pressed", "false");
  await output.click();
  await expect(page.locator("body")).not.toHaveAttribute("data-read");
  await page.getByRole("button", { name: "Voice input" }).click();
  await expect(page.getByText(/Listening… Stop/)).toBeVisible();
  await expect(draft).toHaveValue("");
  const send = page.getByRole("button", { name: "Send", exact: true });
  await expect(send).toBeDisabled();
  await draft.press("Enter");
  await page.getByRole("button", { name: "Stop listening" }).click();
  await expect(draft).toHaveValue("Confirm order");
  await expect(draft).toBeEditable();
  expect(requests).toEqual([]);
  await draft.fill("No");
  await send.click();
  await expect(page.getByRole("log")).toContainText("Checkout stopped");
  await expect(page.locator("body")).toHaveAttribute(
    "data-read",
    /Checkout stopped.*unchanged/,
  );
  expect(requests).toEqual(["No"]);
  expect(await (await page.request.get("/api/orders")).json()).toEqual([]);
  await output.click();
  await expect(page.locator("body")).not.toHaveAttribute("data-read");
});
