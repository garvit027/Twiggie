// @vitest-environment node
import { afterEach, expect, it, vi } from "vitest";
import { events } from "./chat";
import { api, commerce, money, post } from "./api";

afterEach(() => vi.unstubAllGlobals());

it("reassembles fragmented UTF-8 and SSE framing without leaking one message into another", async () => {
  const source = new TextEncoder().encode(
    ': ping\r\n\r\nevent: message_delta\r\ndata: {"text":"₹180 🍛"}\r\n\r\nevent: done\ndata: {"stage":"DISCOVERING","usage":{}}\n\n',
  );
  const body = new ReadableStream<Uint8Array>({
    start(ctrl) {
      for (const byte of source) ctrl.enqueue(Uint8Array.of(byte));
      ctrl.close();
    },
  });
  const result = [];
  for await (const event of events(body)) result.push(event);
  expect(result).toEqual([
    { event: "message_delta", text: "₹180 🍛" },
    { event: "done", stage: "DISCOVERING", usage: {} },
  ]);
});

it("fails closed for malformed order placement frames", async () => {
  const response = new Response('event: order_placed\ndata: {"order_id":\n\n');
  await expect(events(response.body!).next()).rejects.toThrow();
});

it("uses same-origin browser credentials for checkout and respects HTTP 200 refusals", async () => {
  const mock = vi.fn().mockResolvedValue(
    Response.json({
      ok: false,
      error: { reason: "Cart changed.", action: "Review it again." },
    }),
  );
  vi.stubGlobal("fetch", mock);
  await expect(commerce("add_to_cart", { dish_id: "D0001" })).rejects.toThrow(
    "Cart changed. Review it again.",
  );
  expect(mock).toHaveBeenCalledWith(
    "/api/commerce/add_to_cart",
    expect.objectContaining({
      method: "POST",
      credentials: "same-origin",
      headers: { "Content-Type": "application/json", "X-Twiggy": "web" },
    }),
  );
});
it("displays a safe message for non-JSON gateway errors", async () => {
  vi.stubGlobal(
    "fetch",
    vi
      .fn()
      .mockResolvedValue(
        new Response("<html>gateway details</html>", { status: 502 }),
      ),
  );
  await expect(api("/chat", post({ message: "Show dishes" }))).rejects.toThrow(
    "We couldn’t complete this request.",
  );
});
it("formats exact paise and Indian digit grouping", () => {
  expect(money(12345607)).toBe("₹1,23,456.07");
  expect(money(0)).toBe("₹0");
});
