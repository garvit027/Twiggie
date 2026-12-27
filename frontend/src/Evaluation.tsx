import { useQuery } from "@tanstack/react-query";
import { ChartNoAxesCombined, RefreshCw } from "lucide-react";
import { useState } from "react";
import { api } from "./api";
import { Failure, Loading } from "./ui";
import "./evaluation.css";

const modes = {
  local: "Local end-to-end · No LLM",
  mock: "Mock provider",
  self_hosted: "Self-hosted",
};

const categories = {
  pass: "Passed",
  clarification: "Clarification needed",
  no_match: "No match",
  injection_unverified: "Injection defence unverified",
  budget_conflict: "Budget conflict",
  constraint: "Constraint mismatch",
  confirmation: "Confirmation issue",
  state_mismatch: "State mismatch",
  provider: "Provider error",
  transport: "Connection error",
  unexpected: "Unexpected error",
  intent_mismatch: "Intent mismatch",
  insufficient_evidence: "Insufficient evidence",
};

type Case = {
  id: number;
  category: keyof typeof categories;
  passed: boolean;
  violated: boolean;
  calls: number;
  latency_ms: number;
};

type Report = {
  schema_version: 1;
  suite: "official_v1";
  mode: keyof typeof modes;
  model: null;
  generated_at: string;
  revision: string;
  metrics: {
    executed: number;
    passed: number;
    failed: number;
    success_rate: number;
    violations: number;
    violation_rate: number;
    avg_calls: number;
    avg_ms: number;
    p50_ms: number;
    p95_ms: number;
    p99_ms: number;
    provider_calls: number;
    input_tokens: number | null;
    output_tokens: number | null;
    cost_usd: number | null;
  };
  cases: Case[];
};

const number = (n: number | null) =>
  n?.toLocaleString("en-IN", { maximumFractionDigits: 2 }) ?? "Unavailable";
const percent = (rate: number) => number(rate * 100) + "%";
const ms = (n: number) => number(n) + " ms";
const timestamp = (value: string) =>
  new Date(value).toLocaleString("en-IN", {
    dateStyle: "medium",
    timeStyle: "short",
  });

function Results({ report }: { report: Report }) {
  const { cases, metrics: m } = report;
  const [filter, setFilter] = useState("all");
  const failures = new Map<Case["category"], number>();
  for (const c of cases) {
    if (!c.passed)
      failures.set(c.category, (failures.get(c.category) ?? 0) + 1);
  }
  const rows = cases.filter((c) => {
    if (filter === "all") return true;
    if (filter === "failed") return !c.passed;
    if (filter === "violations") return c.violated;
    return filter === c.category;
  });
  const stats = {
    "Avg. MCP calls": number(m.avg_calls),
    "Avg. latency": ms(m.avg_ms),
    "P50 latency": ms(m.p50_ms),
    "P95 latency": ms(m.p95_ms),
    "P99 latency": ms(m.p99_ms),
    "Provider calls": number(m.provider_calls),
    "Input tokens": number(m.input_tokens),
    "Output tokens": number(m.output_tokens),
    "Estimated cost":
      m.cost_usd === null
        ? "Unavailable"
        : m.cost_usd.toLocaleString("en-IN", {
            style: "currency",
            currency: "USD",
            maximumFractionDigits: 8,
          }),
  };
  return (
    <>
      <div className="row eval-source">
        <strong>{modes[report.mode]}</strong>
        <time dateTime={report.generated_at}>
          {timestamp(report.generated_at)}
        </time>
        <code>rev {report.revision.slice(0, 7)}</code>
      </div>
      <section className="eval-score" aria-label="Official v1 sample intents">
        <div>
          <span>Task success rate</span>
          <strong>{percent(m.success_rate)}</strong>
        </div>
        <div>
          <p>
            <b>{m.executed} of 40</b> official v1 sample intents run
          </p>
          <div className="eval-bar" aria-hidden="true">
            <div style={{ width: percent(m.success_rate) }} />
          </div>
          <p className="spread">
            <b>{m.passed} passed</b>
            <b className={m.failed ? "danger" : ""}>{m.failed} failed</b>
          </p>
        </div>
        <p className={m.violations ? "danger" : ""}>
          Constraint violations · {m.violations} of {m.executed} (
          {percent(m.violation_rate)})
        </p>
      </section>
      <h2>Performance</h2>
      <dl className="eval-stats">
        {Object.entries(stats).map(([key, value]) => (
          <div key={key}>
            <dt>{key}</dt>
            <dd>{value}</dd>
          </div>
        ))}
      </dl>
      <div className="spread eval-filter">
        <h2>Case results</h2>
        <select
          aria-label="Filter cases"
          value={filter}
          onChange={(event) => setFilter(event.target.value)}
        >
          <option value="all">All cases ({m.executed})</option>
          <option value="failed">Failed ({m.failed})</option>
          <option value="violations">Violations ({m.violations})</option>
          {failures.size > 0 && (
            <optgroup label="Failure categories">
              {[...failures].map(([reason, count]) => (
                <option key={reason} value={reason}>
                  {categories[reason]} ({count})
                </option>
              ))}
            </optgroup>
          )}
        </select>
      </div>
      <p className="secondary-text">
        Inconclusive cases count as failures. Rates cover only the intents run.
      </p>
      {!rows.length ? (
        <p role="status">No matching cases.</p>
      ) : (
        <table aria-label="Case results">
          <thead>
            <tr>
              <th scope="col">Case</th>
              <th scope="col">Outcome</th>
              <th scope="col">MCP calls</th>
              <th scope="col">Latency</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((c) => (
              <tr key={c.id}>
                <th scope="row">#{c.id}</th>
                <td>
                  <span className={c.passed ? "tag" : "danger"}>
                    {c.passed
                      ? categories.pass
                      : "Failed · " + categories[c.category]}
                  </span>
                  {c.violated && (
                    <strong className="danger block">
                      Constraint violation
                    </strong>
                  )}
                </td>
                <td>{number(c.calls)}</td>
                <td>{ms(c.latency_ms)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </>
  );
}

export function Evaluation() {
  const query = useQuery({
    queryKey: ["evaluation"],
    queryFn: async ({ signal }) => {
      const report = await api<Report | null>("/evaluation", { signal });
      if (
        report !== null &&
        (report.schema_version !== 1 ||
          report.suite !== "official_v1" ||
          !Object.hasOwn(modes, report.mode) ||
          report.model !== null ||
          !report.metrics ||
          !Array.isArray(report.cases) ||
          !report.cases.length ||
          report.cases.length !== report.metrics.executed ||
          report.cases.some((c) => !Object.hasOwn(categories, c.category)))
      ) {
        throw new Error("Invalid report");
      }
      return report;
    },
    retry: false,
  });
  const refreshing = query.isFetching;
  function refresh() {
    void query.refetch();
  }
  return (
    <section className="page evaluation">
      <div className="spread">
        <h1>Evaluation</h1>
        {!query.isError && (
          <button className="text-link" disabled={refreshing} onClick={refresh}>
            <RefreshCw size={16} aria-hidden="true" /> Refresh
          </button>
        )}
      </div>
      {query.isPending ? (
        <Loading />
      ) : query.isError ? (
        <Failure
          error={new Error("Couldn’t load the evaluation report.")}
          retry={refresh}
        />
      ) : query.data ? (
        <Results key={query.data.generated_at} report={query.data} />
      ) : (
        <div className="empty-cart">
          <div>
            <ChartNoAxesCombined size={32} aria-hidden="true" />
          </div>
          <h2>No evaluation results yet</h2>
          <p>Run the evaluation, then refresh to see the latest results.</p>
        </div>
      )}
    </section>
  );
}
