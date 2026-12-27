import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { ChatProvider } from "./ChatProvider";

function renderProvider(response: Response) {
  const fetch = vi.fn().mockResolvedValue(response);
  vi.stubGlobal("fetch", fetch);
  const client = new QueryClient();
  render(
    <QueryClientProvider client={client}>
      <ChatProvider />
    </QueryClientProvider>,
  );
  return { client, fetch };
}

afterEach(() => vi.unstubAllGlobals());

it.each([
  ["self_hosted", null, true, "Self-hosted"],
  ["self_hosted", null, false, "Self-hosted · Setup needed"],
  ["self_hosted", "private-identifier", true, "Self-hosted"],
  ["local", null, false, "Local mode"],
])(
  "labels %s planning with public metadata",
  async (provider, model, configured, label) => {
    const { fetch } = renderProvider(
      Response.json({ provider, model, configured }),
    );
    expect(await screen.findByText(label)).toBeVisible();
    expect(fetch).toHaveBeenCalledWith(
      "/api/chat/provider",
      expect.objectContaining({ credentials: "same-origin" }),
    );
  },
);

it("hides unrecognized provider metadata", async () => {
  const { client } = renderProvider(
    Response.json({
      provider: "unknown",
      model: "private-identifier",
      configured: true,
    }),
  );
  await waitFor(() =>
    expect(client.getQueryState(["chat-provider"])?.status).toBe("success"),
  );
  expect(
    screen.queryByText(/unknown|private-identifier/i),
  ).not.toBeInTheDocument();
});

it("hides metadata errors without claiming local mode", async () => {
  const { client } = renderProvider(
    Response.json({ detail: "private error" }, { status: 503 }),
  );
  await waitFor(() =>
    expect(client.getQueryState(["chat-provider"])?.status).toBe("error"),
  );
  expect(
    screen.queryByText(/private error|Local mode/),
  ).not.toBeInTheDocument();
});
