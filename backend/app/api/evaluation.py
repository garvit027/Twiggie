"""Only the fixed, privacy-filtered evaluation summary is available to the browser."""

from datetime import datetime
from math import isclose
from typing import Annotated, Literal, Self

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator

from app.api.commerce import request_user
from app.core.config import ROOT, public_model

router = APIRouter()
REPORT = ROOT / "evals" / "reports" / "latest.json"


class PublicRecord(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)


Count = Annotated[int, Field(ge=0, le=2**53 - 1)]
Measurement = Annotated[float, Field(ge=0)]
Rate = Annotated[float, Field(ge=0, le=1)]
Sample = Annotated[int, Field(ge=1, le=40)]


class Metrics(PublicRecord):
    executed: Sample
    passed: Count
    failed: Count
    success_rate: Rate
    violations: Count
    violation_rate: Rate
    avg_calls: Measurement
    avg_ms: Measurement
    p50_ms: Measurement
    p95_ms: Measurement
    p99_ms: Measurement
    input_tokens: Count | None
    output_tokens: Count | None
    cost_usd: Measurement | None
    provider_calls: Count


class CaseResult(PublicRecord):
    id: Sample
    passed: bool
    violated: bool
    category: Literal[
        "pass",
        "clarification",
        "no_match",
        "injection_unverified",
        "budget_conflict",
        "constraint",
        "confirmation",
        "state_mismatch",
        "provider",
        "transport",
        "unexpected",
        "intent_mismatch",
        "insufficient_evidence",
    ]
    calls: Count
    latency_ms: Measurement


class EvaluationReport(PublicRecord):
    schema_version: Literal[1]
    suite: Literal["official_v1"]
    mode: Literal["local", "self_hosted", "mock"]
    model: str | None
    generated_at: str = Field(pattern=r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(\.\d{1,6})?(Z|\+00:00)$")
    dataset_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    revision: str = Field(pattern=r"^[0-9a-f]{40}$")
    metrics: Metrics
    cases: list[CaseResult] = Field(min_length=1, max_length=40)

    @field_validator("generated_at")
    @classmethod
    def valid_timestamp(cls, value: str) -> str:
        datetime.fromisoformat(value)
        return value

    @model_validator(mode="after")
    def check_summary(self) -> Self:
        m = self.metrics
        if (
            len(self.cases) != m.executed
            or len({c.id for c in self.cases}) != m.executed
            or any(
                c.passed != (c.category == "pass") or (c.passed and c.violated) for c in self.cases
            )
            or sum(c.passed for c in self.cases) != m.passed
            or sum(c.violated for c in self.cases) != m.violations
            or m.executed != m.passed + m.failed
            or not isclose(m.success_rate, m.passed / m.executed, abs_tol=0.00005)
            or not isclose(m.violation_rate, m.violations / m.executed, abs_tol=0.00005)
            or not m.p50_ms <= m.p95_ms <= m.p99_ms
            or self.model != public_model(self.mode, self.model)
        ):
            raise ValueError("Inconsistent report")
        return self


@router.get("/api/evaluation")
def latest(request: Request, response: Response) -> EvaluationReport | None:
    request_user(request)
    response.headers["Cache-Control"] = "private, no-store"
    try:
        with REPORT.open("rb") as stream:
            # Bound the read even when a detailed private report is copied here by mistake.
            data = stream.read(65537)
            if len(data) <= 65536:
                return EvaluationReport.model_validate_json(data)
    except FileNotFoundError:
        return None
    except (OSError, ValidationError):
        # Validation errors can include fragments of the private payload.
        pass
    raise HTTPException(503, "Evaluation report unavailable", headers={"Cache-Control": "no-store"})
