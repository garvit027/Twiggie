import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { sampleReport } from "../e2e/evaluation.fixture";
import { Evaluation } from "./Evaluation";

function dashboard(...responses: Response[]) {
  const fetch = vi.fn(async () => responses.shift());
  vi.stubGlobal("fetch", fetch);
  render(
    <QueryClientProvider client={new QueryClient()}>
      <Evaluation />
    </QueryClientProvider>,
  );
  return fetch;
}

afterEach(() => vi.unstubAllGlobals());

it("separates missing reports and local results from provider measurements", async () => {
  const fetch = dashboard(
    Response.json(null),
    Response.json({ ...sampleReport, mode: "local" }),
  );
  expect(screen.getByRole("status", { name: "Loading" })).toBeInTheDocument();
  expect(
    await screen.findByText("No evaluation results yet"),
  ).toBeInTheDocument();
  expect(screen.queryByText("Task success rate")).not.toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: "Refresh" }));
  expect(await screen.findByText("Local end-to-end · No LLM")).toBeVisible();
  expect(fetch).toHaveBeenCalledWith(
    "/api/evaluation",
    expect.objectContaining({ credentials: "same-origin" }),
  );
  expect(screen.getByText("50%")).toBeVisible();
  expect(
    screen.getByText("Constraint violations · 1 of 4 (25%)"),
  ).toBeVisible();
  expect(screen.getAllByText("Unavailable")).toHaveLength(3);
});

it("keeps failures, inconclusive cases and violations inspectable by category", async () => {
  dashboard(Response.json(sampleReport));
  expect(await screen.findByText("Mock provider")).toBeVisible();
  const filter = screen.getByRole("combobox", { name: "Filter cases" });
  fireEvent.change(filter, { target: { value: "failed" } });
  expect(screen.getAllByRole("rowheader")).toHaveLength(2);
  fireEvent.change(filter, { target: { value: "insufficient_evidence" } });
  expect(screen.getByRole("rowheader")).toHaveTextContent("#3");
  fireEvent.change(filter, { target: { value: "violations" } });
  expect(screen.getByRole("rowheader")).toHaveTextContent("#2");
  expect(screen.getByText("Constraint violation")).toBeVisible();
});

it("hides server errors and malformed responses, then shows available provider usage on retry", async () => {
  const fetch = dashboard(
    Response.json({ detail: "private" }, { status: 503 }),
    Response.json({
      schema_version: 1,
      suite: "official_v1",
      mode: "mock",
      invalid: "private",
    }),
    Response.json({
      ...sampleReport,
      mode: "self_hosted",
      metrics: {
        ...sampleReport.metrics,
        provider_calls: 4,
        input_tokens: 1234,
        output_tokens: 23,
        cost_usd: 0.000321,
      },
    }),
  );
  expect(await screen.findByRole("alert")).not.toHaveTextContent("private");
  fireEvent.click(screen.getByRole("button", { name: "Try again" }));
  expect(await screen.findByRole("alert")).not.toHaveTextContent("private");
  expect(fetch).toHaveBeenCalledTimes(2);
  fireEvent.click(screen.getByRole("button", { name: "Try again" }));
  expect(await screen.findByText("Self-hosted")).toBeVisible();
  expect(screen.getByText("1,234")).toBeVisible();
  expect(screen.getByText(/0\.000321/)).toBeVisible();
  expect(screen.queryByText("Unavailable")).not.toBeInTheDocument();
});

it("rejects an unrecognized report mode or private model identifier", async () => {
  const fetch = dashboard(
    Response.json({ ...sampleReport, mode: "unknown" }),
    Response.json({
      ...sampleReport,
      mode: "self_hosted",
      model: "private-identifier",
    }),
    Response.json(sampleReport),
  );
  expect(await screen.findByRole("alert")).not.toHaveTextContent("unknown");
  fireEvent.click(screen.getByRole("button", { name: "Try again" }));
  await waitFor(() => expect(fetch).toHaveBeenCalledTimes(2));
  expect(await screen.findByRole("alert")).not.toHaveTextContent(
    "private-identifier",
  );
  fireEvent.click(screen.getByRole("button", { name: "Try again" }));
  expect(await screen.findByText("Mock provider")).toBeVisible();
});
