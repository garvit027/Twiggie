import { createContext, useContext, useEffect, useRef, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import {
  api,
  notify,
  panel,
  post,
  request,
  type Item,
  type Line,
  type Shop,
} from "./api";

export type Trace = {
  tool: string;
  call: number;
  inputs?: Record<string, unknown>;
  elapsed_ms?: number;
  output?: Record<string, unknown>;
  state: "running" | "complete" | "failed";
};
export type Message = {
  role: "user" | "assistant";
  content: string;
  pending?: { startedAt: number; review: boolean };
  traces?: Trace[];
  items?: Item[];
  restaurants?: Shop[];
  error?: string;
  suggestMenus?: boolean;
  orderId?: string;
  tokens?: number;
};
type Transcript = { order_id?: string; messages: Message[]; stage: string };
export type Preview = {
  group_id?: string;
  items: Line[];
  constraints: {
    diet: string;
    allergens: string[];
    budget: number | null;
    minutes: number | null;
    min_spice: number;
    max_spice: number;
  };
  delivery_paise: number;
  total_paise: number;
  expires_at: string;
  stage: string;
  high_value: boolean;
};
type Wire = { conversation_id: string; request_id: string } & (
  | ({
      event: "tool_call_started" | "tool_call_completed" | "tool_call_failed";
    } & Trace)
  | { event: "message_delta"; text: string }
  | { event: "error"; code: string; message: string }
  | { event: "recommendation"; item?: Item; restaurants?: Shop[] }
  | { event: "order_placed"; order_id: string }
  | ({ event: "confirmation_required" } & Preview)
  | { event: "done"; stage: string; usage: { total_token_count?: number } }
  | { event: "cart_updated" | "model_usage" }
);
export async function* events(body: ReadableStream<Uint8Array>) {
  const reader = body.getReader(),
    decoder = new TextDecoder();
  let pending = "";
  try {
    while (true) {
      const { value, done } = await reader.read();
      if (done) break;
      pending += decoder.decode(value, { stream: true });
      const frames = pending.split(/\r?\n\r?\n/);
      pending = frames.pop()!;
      for (const frame of frames) {
        const lines = frame.split(/\r?\n/);
        const event = lines
          .find((s) => s.startsWith("event:"))
          ?.slice(6)
          .trim();
        const data = lines
          .filter((s) => s.startsWith("data:"))
          .map((s) => s.slice(5))
          .join("\n");
        if (event && data) yield { ...JSON.parse(data), event } as Wire;
      }
    }
  } finally {
    await reader.cancel();
  }
}

const activeKey = "twiggy.thread";
export function useConversation() {
  const client = useQueryClient();
  // Only live, completed replies can be read aloud. Selecting a thread stops playback.
  const onReplyRef = useRef<((text: string | null) => void) | null>(null);
  const [id, setId] = useState(() => sessionStorage.getItem(activeKey));
  const stream = useRef<AbortController | null>(null);
  const [live, setLive] = useState<Message[]>([]);
  const [preview, setPreview] = useState<Preview | null>(null);
  const [placed, setPlaced] = useState<string | null>(null);
  const pending = live[1]?.pending;
  const transcript = useQuery({
    queryKey: ["transcript", id],
    enabled: !!id,
    staleTime: Infinity,
    queryFn: ({ signal }) =>
      api<Transcript>("/conversations/" + id, { signal }),
  });
  const history = transcript.data?.messages ?? [];
  function select(next: string | null) {
    onReplyRef.current?.(null);
    stream.current?.abort();
    stream.current = null;
    setLive([]);
    setPreview(null);
    setPlaced(null);
    if (next) sessionStorage.setItem(activeKey, next);
    else sessionStorage.removeItem(activeKey);
    setId(next);
    panel(null);
  }
  useEffect(() => {
    const clear = () => select(null);
    window.addEventListener("profile-saved", clear);
    return () => {
      stream.current?.abort();
      stream.current = null;
      window.removeEventListener("profile-saved", clear);
    };
  }, []);
  async function send(message: string, review = false) {
    if (!message.trim() || stream.current || transcript.isFetching) return;
    onReplyRef.current?.(null);
    const controller = new AbortController();
    stream.current = controller;
    const user: Message = { role: "user", content: message };
    const reply: Message = {
      role: "assistant",
      content: "",
      traces: [],
      items: [],
    };
    let tracked = transcript.data?.order_id;
    let received: Preview | null = null;
    let complete = false,
      thread = id,
      stage = "DISCOVERING";
    setPreview(null);
    setPlaced(null);
    panel(null);
    // One clock per turn, including the initial connection and every SSE frame.
    // Keep the in-progress tool trace separate from the visible placeholder.
    setLive([
      user,
      {
        role: "assistant",
        content: "",
        pending: { startedAt: performance.now(), review },
      },
    ]);
    try {
      const response = await request("/chat", {
        ...post({ message, conversation_id: id }),
        signal: controller.signal,
      });
      if (
        !response.body ||
        !response.headers.get("content-type")?.startsWith("text/event-stream")
      )
        throw new Error("Chat streaming is unavailable.");
      for await (const data of events(response.body)) {
        if (controller.signal.aborted) return;
        if (thread && thread !== data.conversation_id)
          throw new Error("Conversation changed. Please reopen it.");
        thread = data.conversation_id;
        switch (data.event) {
          case "message_delta":
            if (!reply.error) reply.content += data.text;
            break;
          case "recommendation":
            if (data.item) reply.items!.push(data.item);
            if (data.restaurants) reply.restaurants = data.restaurants;
            break;
          case "tool_call_started":
            reply.traces!.push({
              tool: data.tool,
              call: data.call,
              state: "running",
              inputs: data.inputs,
            });
            break;
          case "tool_call_completed":
          case "tool_call_failed":
            if (
              data.event === "tool_call_completed" &&
              typeof data.output?.order_id === "string"
            )
              tracked = data.output.order_id;
            reply.traces = reply.traces!.map((t) =>
              t.call === data.call
                ? {
                    ...t,
                    elapsed_ms: data.elapsed_ms,
                    output: data.output,
                    state:
                      data.event === "tool_call_completed"
                        ? "complete"
                        : "failed",
                  }
                : t,
            );
            break;
          case "cart_updated":
            void client.invalidateQueries({ queryKey: ["cart"] });
            break;
          case "confirmation_required":
            received = data;
            break;
          case "order_placed":
            tracked = reply.orderId = data.order_id;
            break;
          case "error": {
            const providerError = [
              "PROVIDER_CONFIG",
              "PROVIDER_QUOTA",
              "PROVIDER",
              "RATE_LIMIT",
            ].includes(data.code);
            reply.error = providerError
              ? "Genie couldn’t process that request right now."
              : data.code === "TIMEOUT"
                ? "Request timed out. Check your cart or orders before retrying."
                : data.message;
            reply.suggestMenus = providerError || data.code === "TIMEOUT";
            break;
          }
          case "done":
            stage = data.stage;
            reply.tokens = data.usage?.total_token_count;
            complete = true;
            break;
        }
        if (complete) break;
      }
      if (!complete || !thread)
        throw new Error(
          "Stream interrupted. Check your cart or orders before retrying.",
        );
      if (controller.signal.aborted) return;
      if (!reply.error) setPreview(received);
      if (reply.orderId) setPlaced(reply.orderId);
      if (!reply.error && reply.content) onReplyRef.current?.(reply.content);
    } catch (e) {
      if (controller.signal.aborted) return;
      reply.error = e instanceof Error ? e.message : "Could not reach Genie.";
    } finally {
      if (stream.current === controller) {
        stream.current = null;
        if (reply.error && review) notify(reply.error, true);
        if (thread) {
          client.setQueryData(["transcript", thread], {
            order_id: tracked,
            messages: [...history, user, reply],
            stage,
          });
          sessionStorage.setItem(activeKey, thread);
          setId(thread);
          setLive([]);
        } else {
          setLive([user, reply]);
        }
        for (const key of [
          "history",
          "cart",
          "orders",
          "groups",
          "me",
          "catalogue",
          "picks",
        ])
          void client.invalidateQueries({ queryKey: [key] });
      }
    }
  }
  return {
    id,
    tracked: transcript.data?.order_id,
    onReplyRef,
    select,
    send,
    preview,
    placed,
    reviewing: pending?.review ? pending : null,
    close: () => {
      setPreview(null);
      setPlaced(null);
    },
    messages: [...history, ...live],
    loading: transcript.isFetching,
    error: transcript.error,
    busy: !!pending,
  };
}
export const Genie = createContext<ReturnType<typeof useConversation> | null>(
  null,
);
export function useGenie() {
  return useContext(Genie)!;
}
