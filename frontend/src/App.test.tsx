import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { App } from "./App";
import { usePreferences } from "./health";

function renderDashboard() {
  const client = new QueryClient();
  render(
    <QueryClientProvider client={client}>
      <App />
    </QueryClientProvider>,
  );
}

afterEach(() => {
  vi.unstubAllGlobals();
  usePreferences.setState({ autoRefresh: true });
});

it("reports success only after both health endpoints respond", async () => {
  const fetch = vi.fn(async (path: string) =>
    Response.json({ status: path === "/health" ? "ok" : "ready" }),
  );
  vi.stubGlobal("fetch", fetch);
  renderDashboard();
  expect(screen.getByText("Checking services")).toBeInTheDocument();
  expect(
    await screen.findByText("All systems operational"),
  ).toBeInTheDocument();
  expect(screen.getByText("Connected")).toBeInTheDocument();
  expect(fetch.mock.calls.map(([path]) => path)).toEqual([
    "/health",
    "/health/ready",
  ]);
});

it("shows a database failure separately and recovers on manual refresh", async () => {
  const fetch = vi
    .fn()
    .mockResolvedValueOnce(Response.json({ status: "ok" }))
    .mockResolvedValueOnce(
      Response.json({ status: "unavailable" }, { status: 503 }),
    )
    .mockResolvedValueOnce(Response.json({ status: "ok" }))
    .mockResolvedValueOnce(Response.json({ status: "ready" }));
  vi.stubGlobal("fetch", fetch);
  renderDashboard();
  expect(await screen.findByText("Database unavailable")).toBeInTheDocument();
  expect(screen.getByText("Healthy")).toBeInTheDocument();
  const toggle = screen.getByRole("switch");
  fireEvent.click(toggle);
  expect(toggle).not.toBeChecked();
  fireEvent.click(screen.getByRole("button", { name: "Refresh" }));
  expect(
    await screen.findByText("All systems operational"),
  ).toBeInTheDocument();
  expect(fetch).toHaveBeenCalledTimes(4);
});

it("does not infer database status after a network failure", async () => {
  vi.stubGlobal(
    "fetch",
    vi.fn().mockRejectedValue(new TypeError("connection failed")),
  );
  renderDashboard();
  expect(await screen.findByText("API check failed")).toBeInTheDocument();
  expect(screen.getAllByText("Unverified")).toHaveLength(2);
});

it("rejects unexpected response bodies even on HTTP 200", async () => {
  vi.stubGlobal(
    "fetch",
    vi.fn(async () => Response.json({ status: "ok" })),
  );
  renderDashboard();
  expect(await screen.findByText("Readiness check failed")).toBeInTheDocument();
  expect(screen.getByText("Unverified")).toBeInTheDocument();
});
