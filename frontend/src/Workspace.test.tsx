import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { afterEach, expect, it, vi } from "vitest";
import { Genie, useConversation } from "./chat";
import { Workspace } from "./Workspace";

function Chat() {
  const chat = useConversation();
  return (
    <Genie.Provider value={chat}>
      <button onClick={() => chat.select(null)}>New chat</button>
      <Workspace />
    </Genie.Provider>
  );
}

function start() {
  vi.useFakeTimers();
  const client = new QueryClient();
  const user = { email: "test@example.org" };
  client.setQueryData(["me"], user);
  let connect!: () => void;
  let signal!: AbortSignal;
  let stream!: ReadableStreamDefaultController<Uint8Array>;
  const body = new ReadableStream<Uint8Array>({
    start(controller) {
      stream = controller;
    },
  });
  vi.stubGlobal("fetch", (path: string, options: RequestInit) => {
    if (path === "/api/chat") {
      signal = options.signal!;
      return new Promise<Response>((resolve) => {
        connect = () =>
          resolve(
            new Response(body, {
              headers: { "Content-Type": "text/event-stream" },
            }),
          );
      });
    }
    if (path === "/api/me") return Response.json(user);
    if (path === "/api/orders") return Response.json([]);
    return Response.json({ ok: true, items: [] });
  });
  render(
    <MemoryRouter>
      <QueryClientProvider client={client}>
        <Chat />
      </QueryClientProvider>
    </MemoryRouter>,
  );
  fireEvent.click(screen.getByRole("button", { name: "Show dishes" }));
  function emit(event: string, data: Record<string, unknown> = {}) {
    const frame = JSON.stringify({ conversation_id: "thread", ...data });
    stream.enqueue(
      new TextEncoder().encode(`event: ${event}\ndata: ${frame}\n\n`),
    );
  }
  return { connect, emit, signal, stream };
}

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
  sessionStorage.clear();
});

it("times a single turn from submit through done and then shows the actual trace", async () => {
  const { connect, emit } = start();
  const timer = screen.getByRole("timer", { name: "Elapsed time" });
  expect(timer).toHaveTextContent("00:00");
  act(() => vi.advanceTimersByTime(2000));
  expect(timer).toHaveTextContent("00:02");
  const tool = { call: 1, tool: "recommend_dishes" };
  await act(async () => {
    connect();
    emit("tool_call_started", tool);
    emit("model_usage");
    emit("tool_call_completed", { ...tool, elapsed_ms: 32 });
    emit("message_delta", { text: "No available dishes." });
    await vi.advanceTimersByTimeAsync(59000);
  });
  expect(timer).toHaveTextContent("01:01");
  expect(screen.getByRole("log")).toHaveTextContent(/Show dishes01:01$/);
  await act(async () => emit("done", { usage: { total_token_count: 246 } }));
  expect(screen.queryByRole("timer")).toBeNull();
  expect(screen.getByText("No available dishes.")).toBeVisible();
  expect(screen.getByText("recommend_dishes")).toBeVisible();
  expect(screen.getByText("32 ms")).toBeVisible();
  expect(screen.getByText("246 model tokens")).toBeVisible();
});

it("clears the clock and keeps terminal provider errors neutral", async () => {
  const { connect, emit } = start();
  await act(async () => {
    connect();
    emit("error", { code: "PROVIDER_QUOTA", message: "Quota exhausted" });
    emit("message_delta", { text: "Quota exhausted" });
    emit("done");
  });
  expect(screen.queryByRole("timer")).toBeNull();
  expect(screen.getByRole("alert")).toHaveTextContent("Genie couldn’t process");
  expect(screen.queryByText(/quota/i)).toBeNull();
  expect(screen.getByRole("button", { name: "Show dishes" })).toBeEnabled();
});

it("removes the timer when an SSE stream ends without a result", async () => {
  const { connect, stream } = start();
  await act(async () => {
    connect();
    stream.close();
  });
  expect(screen.queryByRole("timer")).toBeNull();
  expect(screen.getByRole("alert")).toHaveTextContent("Stream interrupted");
});

it("drops the timer and stale replies after a thread change", async () => {
  const { connect, emit, signal } = start();
  fireEvent.click(screen.getByRole("button", { name: "New chat" }));
  expect(signal.aborted).toBe(true);
  await act(async () => {
    connect();
    emit("message_delta", { text: "Late reply" });
    emit("done");
  });
  expect(screen.queryByRole("timer")).toBeNull();
  expect(screen.queryByText("Late reply")).toBeNull();
  expect(sessionStorage.getItem("twiggy.thread")).toBeNull();
});
