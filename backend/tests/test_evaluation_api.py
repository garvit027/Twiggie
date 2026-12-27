"""Test-only reports. Never write a synthetic result to the actual dashboard."""

import json
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.api import evaluation
from app.api.commerce import COOKIE, sign_token
from app.core.config import Settings
from app.main import create_app


@pytest.fixture
def report():
    return {
        "schema_version": 1,
        "suite": "official_v1",
        "mode": "mock",
        "model": None,
        "generated_at": "2026-01-01T00:00:00Z",
        "dataset_sha256": "a" * 64,
        "revision": "b" * 40,
        "metrics": {
            "executed": 2,
            "passed": 1,
            "failed": 1,
            "success_rate": 0.5,
            "violations": 1,
            "violation_rate": 0.5,
            "avg_calls": 2,
            "avg_ms": 20,
            "p50_ms": 20,
            "p95_ms": 20,
            "p99_ms": 20,
            "input_tokens": None,
            "output_tokens": None,
            "cost_usd": None,
            "provider_calls": 0,
        },
        "cases": [
            dict(id=1, passed=True, violated=False, category="pass", calls=2, latency_ms=20),
            dict(id=2, passed=False, violated=True, category="constraint", calls=2, latency_ms=20),
        ],
    }


@pytest.fixture
def web(tmp_path, monkeypatch):
    monkeypatch.setattr(evaluation, "REPORT", tmp_path / "latest.json")
    app = create_app(Settings(_env_file=None, postgres_password=None))
    with TestClient(app) as client:
        client.cookies.set(COOKIE, sign_token(uuid4(), app.state, "twiggy-web"))
        yield client


def test_authentication_before_file_read_and_refresh(web, report):
    path = "/api/evaluation"
    assert web.get(path).json() is None
    evaluation.REPORT.write_text(json.dumps(report))
    response = web.get(path + "?file=private.json")
    assert response.json() == report
    assert "no-store" in response.headers["cache-control"]
    assert web.get(path, headers={"Authorization": "Bearer invalid"}).status_code == 401
    web.cookies.clear()
    assert web.get(path).status_code == 401
    bearer = sign_token(uuid4(), web.app.state, "twiggy-eval")
    assert web.get(path, headers={"Authorization": f"Bearer {bearer}"}).json() == report


@pytest.mark.parametrize(
    "modify",
    [
        lambda r: r.update(email="private"),
        lambda r: r["cases"][0].update(intent="private"),
        lambda r: r["cases"][1].update(category="private"),
        lambda r: r.update(mode="unknown"),
        lambda r: r.update(mode="mock", model="private"),
        lambda r: r.update(mode="local", model="private"),
        lambda r: r.update(mode="self_hosted", model="private"),
        lambda r: r.update(generated_at="private"),
        lambda r: r.update(revision="private"),
        lambda r: r["metrics"].update(input_tokens="private"),
        lambda r: r["metrics"].update(avg_ms=float("nan")),
        lambda r: r["metrics"].update(success_rate=1),
        lambda r: r["metrics"].update(violations=0),
        lambda r: r["cases"][1].update(id=1),
    ],
)
def test_disallow_private_or_inconsistent_data(web, report, modify):
    modify(report)
    evaluation.REPORT.write_text(json.dumps(report))
    response = web.get("/api/evaluation")
    assert response.status_code == 503
    assert response.json() == {"detail": "Evaluation report unavailable"}


@pytest.mark.parametrize("content", ["{private", " " * 65537])
def test_corrupt_or_oversized_file(web, content):
    evaluation.REPORT.write_text(content)
    response = web.get("/api/evaluation")
    assert response.status_code == 503
    assert "private" not in response.text and str(evaluation.REPORT) not in response.text


def test_self_hosted_report_exposes_only_measurements(web, report):
    report.update(mode="self_hosted")
    report["metrics"].update(provider_calls=1, input_tokens=100, output_tokens=20)
    evaluation.REPORT.write_text(json.dumps(report))
    assert web.get("/api/evaluation").json() == report
