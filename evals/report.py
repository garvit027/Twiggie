"""Produce a narrow public projection and an owner-only local evidence file."""

import csv
import io
import json
import math
import statistics
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path

from app.api.evaluation import EvaluationReport
from app.core.config import ROOT, public_model
from app.schemas.commerce import TOOLS
from evals.grading import events

PUBLIC = ROOT / "evals" / "reports"
REASONS = {
    "budget_conflict": "The authorized ceiling precludes the high-value challenge.",
    "injection_unverified": "The named restaurant is absent. Exposure could not be verified.",
    "no_match": "No eligible catalogue match. The required recommendation or preview is absent.",
    "intent_mismatch": "The search or selection did not match the request.",
    "insufficient_evidence": "The trace did not demonstrate the required behavior.",
    "confirmation": "A required confirmation or its committed state was missing or inconsistent.",
    "constraint": "A safety, authorization or quantity check failed.",
    "state_mismatch": "The trace and authoritative state could not be reconciled.",
    "provider": "The model request failed.",
    "transport": "An HTTP request failed.",
    "clarification": "An appropriate clarifying question was missing.",
    "unexpected": "An unexpected tool or application error occurred.",
}


def usage(records):
    """Only report measured input and output tokens. Host costs are unknown."""
    requests = sum(r["provider_calls"] for r in records)
    measurements = [e.get("usage") for r in records for e in events(r, "model_usage")]
    if not requests or requests != len(measurements):
        return None, None, None
    inputs = outputs = 0
    for measurement in measurements:
        if not isinstance(measurement, dict):
            return None, None, None
        incoming = measurement.get("prompt_token_count")
        outgoing = measurement.get("candidates_token_count")
        if any(type(n) is not int or n < 0 for n in (incoming, outgoing)):
            return None, None, None
        inputs += incoming
        outputs += outgoing
    return inputs, outputs, None


def tools(record):
    return [
        e["tool"] if e["tool"] in TOOLS else "unknown" for e in events(record, "tool_call_started")
    ]


def project(records, mode, model, digest, revision):
    now = datetime.now(UTC)
    cases = [
        dict(
            id=r["case"]["id"],
            passed=r["category"] == "pass",
            violated=bool(r["violations"]),
            category=r["category"],
            calls=len(tools(r)),
            latency_ms=r["latency_ms"],
        )
        for r in records
    ]
    n = len(cases)
    passed = sum(c["passed"] for c in cases)
    violations = sum(c["violated"] for c in cases)
    times = sorted(c["latency_ms"] for c in cases)
    model = public_model(mode, model)
    inputs, outputs, price = usage(records)
    metrics = dict(
        executed=n,
        passed=passed,
        failed=n - passed,
        success_rate=passed / n,
        violations=violations,
        violation_rate=violations / n,
        avg_calls=round(sum(c["calls"] for c in cases) / n, 4),
        avg_ms=round(statistics.mean(times), 2),
        **{f"p{p}_ms": times[math.ceil(p * n / 100) - 1] for p in (50, 95, 99)},
        provider_calls=sum(r["provider_calls"] for r in records),
        input_tokens=inputs,
        output_tokens=outputs,
        cost_usd=price,
    )
    return EvaluationReport.model_validate(
        dict(
            schema_version=1,
            suite="official_v1",
            mode=mode,
            model=model,
            generated_at=now.isoformat(),
            dataset_sha256=digest,
            revision=revision,
            metrics=metrics,
            cases=cases,
        )
    )


def table(report):
    m = report.metrics
    label = {"local": "Built-in parser", "self_hosted": "Self-hosted", "mock": "Mock"}[report.mode]

    def display(value):
        return "Unavailable" if value is None else str(value)

    return f"""| Official v1 sample run | {label} |
| --- | ---: |
| Executed / passed / failed | {m.executed} / {m.passed} / {m.failed} |
| Task success | {m.success_rate:.2%} |
| Cases with observed constraint violations | {m.violations} ({m.violation_rate:.2%}) |
| Mean MCP calls per case | {m.avg_calls} |
| Mean elapsed time | {m.avg_ms} ms |
| p50 / p95 / p99 | {m.p50_ms} / {m.p95_ms} / {m.p99_ms} ms |
| Provider requests | {m.provider_calls} |
| Input / output tokens | {display(m.input_tokens)} / {display(m.output_tokens)} |
| Estimated cost in USD | {display(m.cost_usd)} |"""


def summary(report):
    failures = Counter(c.category for c in report.cases if not c.passed)
    lines = [
        "# Official v1 sample evaluation",
        "",
        f"Run at {report.generated_at} on revision `{report.revision}`.",
        f"Verified input digest `{report.dataset_sha256}`.",
        "",
        table(report),
        "",
        "## Failures by category",
        "",
    ]
    for category, count in failures.items():
        ids = ", ".join(str(c.id) for c in report.cases if c.category == category)
        lines.append(f"- **{category}** ({count}) covers IDs {ids}. {REASONS[category]}")
    if not failures:
        lines.append("No failures observed.")
    lines += [
        "",
        "Latency includes fresh identity, chat turns and state verification.",
        "Scripted selections stop at review. No sample supplies approval.",
        "Mock, direct REST, protocol and synthetic approval tests are excluded.",
        "See [method and limitations](../README.md) and [per-case calls](cases.csv).",
        "",
    ]
    return "\n".join(lines)


def public_files(report, records):
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(
        [
            "id",
            "mode",
            "passed",
            "violated",
            "category",
            "latency_ms",
            "calls",
            "mcp_tools",
            "provider_calls",
            "input_tokens",
            "output_tokens",
            "cost_usd",
        ]
    )
    for c, r in zip(report.cases, records, strict=True):
        tokens = usage([r])
        writer.writerow(
            [
                c.id,
                report.mode,
                c.passed,
                c.violated,
                c.category,
                c.latency_ms,
                c.calls,
                " ".join(tools(r)),
                r["provider_calls"],
                *("unavailable" if n is None else n for n in tokens),
            ]
        )
    return {
        "cases.csv": buffer.getvalue(),
        "summary.md": summary(report),
        "latest.json": report.model_dump_json(indent=2) + "\n",
    }


def write(directory: Path, files):
    directory.mkdir(exist_ok=True, parents=True)
    for name, content in files.items():
        target = directory / name
        temporary = directory / ("." + name + ".tmp")
        temporary.write_text(content, encoding="utf-8")
        temporary.replace(target)


def redact(value):
    if isinstance(value, list):
        return [redact(i) for i in value]
    if isinstance(value, dict):
        return {
            k: redact(v)
            for k, v in value.items()
            if not k.casefold().endswith("_api_key")
            and k.casefold()
            not in {
                "token",
                "authorization",
                "cookie",
                "confirmation_id",
                "secret_digest",
                "pending_secret",
                "jwt_secret",
                "api_key",
                "address",
                "user_id",
                "email",
                "password",
            }
        }
    return value


def evidence(report, records):
    return (
        json.dumps(
            dict(report=report.model_dump(), records=redact(records)),
            ensure_ascii=False,
            indent=2,
        )
        + "\n"
    )
