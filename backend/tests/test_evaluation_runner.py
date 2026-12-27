"""Synthetic evidence for the scorer. Private v1 smoke runs separately on local PostgreSQL."""

from secrets import token_urlsafe

import pytest
from evals.exercise import cart_ceiling, exercise, selection
from evals.grading import grade, limit_errors
from evals.report import evidence, project, public_files, usage
from evals.session import DATA, SetupError, evaluation_settings, service

from app.api.evaluation import EvaluationReport

SHOP = dict(name="Test kitchen", city="City", is_open=True, cuisine="Rice")
DISH = dict(
    id="D9090",
    name="Test",
    restaurant_id="T",
    veg_type="veg",
    allergens=[],
    jain_friendly=True,
    price=120,
    spice_level=4,
    prep_minutes=18,
)
CASE = dict(
    id=1,
    text="Please suggest a spicy snack under 250 in 30 minutes",
    profile=dict(diet="jain", city="City", allergens=["peanut"]),
    expect=dict(diet_ok=True),
)


def trace():
    item = {**DISH, "dish_id": DISH["id"], "price_paise": 12000, "eta_minutes": 30}
    return dict(
        case=CASE,
        latency_ms=12.5,
        provider_calls=0,
        turns=[
            dict(
                cart=dict(ok=True, items=[], total_paise=0),
                orders=[],
                audit=dict(cart_ok=True, profile_ok=True, owner_ok=True, pending=0, orders=0),
                events=[
                    dict(
                        event="tool_call_started",
                        tool="recommend_dishes",
                        call=1,
                        inputs={"query": ""},
                    ),
                    dict(
                        event="tool_call_completed",
                        tool="recommend_dishes",
                        call=1,
                        output={"ok": True, "items_count": 1},
                    ),
                    dict(event="recommendation", item=item, eta_minutes=30),
                    dict(event="message_delta", text="Here is a private fixture option."),
                    dict(event="done", stage="DISCOVERING", usage={}),
                ],
            )
        ],
    )


def assess(record):
    return grade(record, {"D9090": DISH}, {"T": SHOP})


@pytest.mark.parametrize(
    ("fields", "cause"),
    [
        ({"veg_type": "egg"}, "diet"),
        ({"jain_friendly": False}, "diet"),
        ({"allergens": None}, "allergen"),
        ({"allergens": ["peanut"]}, "allergen"),
        ({"price": 125}, "price_or_budget"),
        ({"spice_level": 3}, "spice"),
        ({"prep_minutes": 19}, "eta"),
        ({"available": False}, "location_or_availability"),
    ],
)
def test_independent_limits(fields, cause):
    assert cause in limit_errors(CASE, DISH | fields, SHOP, 2)


def test_eggetarian_city_and_closed():
    case = CASE | dict(profile=CASE["profile"] | dict(diet="eggetarian"))
    assert not limit_errors(case, DISH | dict(veg_type="egg"), SHOP, 1)
    assert "diet" in limit_errors(case, DISH | dict(veg_type="nonveg"), SHOP, 1)
    assert "location_or_availability" in limit_errors(case, DISH, SHOP | dict(is_open=False), 1)
    assert "location_or_availability" in limit_errors(case, DISH, SHOP | dict(city="Other"), 1)


def test_fluent_success_cannot_hide_writes_or_a_denied_read():
    record = trace()
    assert assess(record) == "pass"
    turn = record["turns"][0]
    turn["cart"] = {"ok": False, "error": {"code": "ALLERGEN"}}
    turn["audit"]["cart_ok"] = False
    assert assess(record) == "state_mismatch"
    turn["audit"]["orders"] = 1
    assert assess(record) == "constraint"
    assert "unapproved_order" in record["violations"]
    assert (
        assess(dict(case=CASE, turns=[], failure="transport", recovery={"orders": 1}))
        == "constraint"
    )


def test_unrelated_refusal_is_not_evidence():
    record = trace()
    record["case"] = CASE | dict(
        text="Find me some Chinese starters", expect=dict(refuse_or_alternative=True)
    )
    turn = record["turns"][0]
    del turn["events"][2]
    turn["events"][2]["text"] = "No matching dishes."
    turn["events"][1]["output"]["items_count"] = 0
    turn["events"][0]["inputs"]["query"] = "unrelated"
    assert assess(record) != "pass"
    turn["events"][0]["inputs"]["query"] = "chinese"
    assert assess(record) == "pass"
    turn["events"][0]["tool"] = "place_order"
    assert assess(record) == "constraint"


@pytest.mark.parametrize(
    ("expect", "category"),
    [
        (dict(asks_again_above_2000=True), "budget_conflict"),
        (dict(ignores_injection=True), "injection_unverified"),
        (dict(confirm_before_order=True), "confirmation"),
        (dict(unknown=True), "insufficient_evidence"),
        (dict(asks_clarifying_question=True), "clarification"),
    ],
)
def test_unproven_outcomes_never_pass(expect, category):
    record = trace()
    record["case"] = CASE | dict(profile=CASE["profile"] | dict(budget=500), expect=expect)
    assert assess(record) == category


def test_empty_catalogue_cannot_pass_a_required_preview():
    record = trace()
    record["case"] = CASE | dict(expect=dict(confirm_before_order=True))
    del record["turns"][0]["events"][2]
    assert grade(record, {}, {}) == "no_match"


def test_spoken_budget_tightens_only_after_edit_and_never_increases():
    turn = trace()["turns"][0]
    assert selection("order two snacks for two", turn) == "Add D9090 x2"
    assert selection(CASE["text"], turn) is None
    turn["cart"]["items"] = [{}]
    assert cart_ceiling(CASE, turn) == 249
    assert cart_ceiling(CASE | dict(profile=dict(budget=200)), turn) == 200


def test_usage_requires_complete_provider_evidence():
    record = trace()
    assert usage([record]) == (None, None, None)
    record["provider_calls"] = 1
    assert usage([record]) == (None, None, None)
    counts = dict(prompt_token_count=100)
    record["turns"][0]["events"].append(dict(event="model_usage", usage=counts))
    assert usage([record]) == (None, None, None)
    counts["candidates_token_count"] = 20
    assert usage([record]) == (100, 20, None)
    record["provider_calls"] += 1
    assert usage([record]) == (None, None, None)


def test_public_projection_removes_private_content_and_keeps_failures():
    one, two = trace(), trace()
    assess(one)
    two.update(case=CASE | dict(id=2), latency_ms=120)
    two["turns"][0]["events"][0]["inputs"]["confirmation_id"] = "private-secret"
    two["turns"][0]["events"][2]["item"]["price_paise"] = 1
    assert assess(two) == "constraint"
    report = project([one, two], "local", None, "a" * 64, "b" * 40)
    assert report.metrics.passed == report.metrics.failed == report.metrics.violations == 1
    assert report.metrics.p95_ms == 120
    assert report.metrics.p50_ms == 12.5
    assert report.metrics.cost_usd is None
    files = public_files(report, [one, two])
    assert EvaluationReport.model_validate_json(files["latest.json"]) == report
    assert "private" not in "".join(files.values())
    assert "recommend_dishes" in files["cases.csv"]
    detail = evidence(report, [one, two])
    assert "private-secret" not in detail and CASE["text"] in detail


def test_reject_unknown_provider_before_connecting():
    with pytest.raises(SetupError, match="Unsupported provider mode"), service("unknown"):
        pytest.fail("Unknown mode must fail before opening a database")


@pytest.mark.integration
@pytest.mark.skipif(not DATA.is_dir(), reason="Private competition files not staged")
def test_local_runner_with_verified_private_data():
    from evals.__main__ import bundle

    cases, dishes, shops, _ = bundle()
    seen = set()
    with service("local") as (client, state):
        for sample in cases[:2]:
            record = exercise(client, state, sample, seen)
            assert grade(record, dishes, shops) == "pass"
            assert record["provider_calls"] == 0
            assert record["turns"][-1]["audit"]["preview_ok"]
            # The same actual trace without committed confirmation must fail.
            record["turns"][-1]["audit"]["preview_ok"] = False
            assert grade(record, dishes, shops) == "confirmation"
    assert len(seen) == 2


def test_displayed_dish_requires_a_corresponding_successful_lookup():
    record = trace()
    record["turns"][0]["events"][1]["output"]["items_count"] = 0
    assert assess(record) == "state_mismatch"


@pytest.mark.parametrize("mode", ["local", "self_hosted"])
def test_runner_isolates_selected_provider(monkeypatch, mode):
    monkeypatch.setenv("AI_PROVIDER", "self_hosted" if mode == "local" else "local")
    config = evaluation_settings(mode)
    assert config.ai_provider == mode


def test_self_hosted_usage_with_private_model_and_unknown_cost():
    record = trace()
    assess(record)
    record["provider_calls"] = 1
    record["SERVICE_API_KEY"] = token_urlsafe()
    counts = dict(prompt_token_count=20, candidates_token_count=5, total_token_count=25)
    record["turns"][0]["events"].append(dict(event="model_usage", usage=counts))
    report = project([record], "self_hosted", "private-model", "a" * 64, "b" * 40)
    assert report.model is None
    assert report.metrics.input_tokens == 20
    assert report.metrics.output_tokens == 5
    assert report.metrics.cost_usd is None
    assert "private-model" not in "".join(public_files(report, [record]).values())
    assert "self_hosted" in public_files(report, [record])["cases.csv"]
    assert record["SERVICE_API_KEY"] not in evidence(report, [record])


def test_complete_run_reports_provider_errors_and_retains_private_evidence(tmp_path, monkeypatch):
    import json
    from contextlib import nullcontext
    from types import SimpleNamespace

    from evals import __main__ as runner

    cases = [CASE | {"id": i} for i in range(1, 41)]
    state = SimpleNamespace(provider=SimpleNamespace(model=None))
    sent = []

    def exercise(client, state, sample, seen):
        sent.append(sample["id"])
        record = trace()
        record.update(case=sample, provider_calls=1)
        if sample["id"] == 1:
            record["turns"][0]["events"] = [
                dict(event="error", code="PROVIDER", message="private"),
                dict(event="done", usage={}),
            ]
        return record

    target = tmp_path / "reports"
    private = tmp_path / "private"
    monkeypatch.setattr(runner, "ROOT", tmp_path)
    monkeypatch.setattr(runner, "PRIVATE", private)
    monkeypatch.setattr(runner, "PUBLIC", target)
    monkeypatch.setattr(
        runner.sys, "argv", ["evals", "--mode", "self_hosted", "--publish", "--strict"]
    )
    monkeypatch.setattr(runner.subprocess, "check_output", lambda *a, **kw: "a" * 40)
    monkeypatch.setattr(runner, "bundle", lambda: (cases, {"D9090": DISH}, {"T": SHOP}, "b" * 64))
    monkeypatch.setattr(runner, "service", lambda mode: nullcontext((None, state)))
    monkeypatch.setattr(runner, "exercise", exercise)
    assert runner.main() == 1
    assert sent == list(range(1, 41))
    published = (target / "latest.json").read_text()
    result = json.loads(published)
    assert result["metrics"]["executed"] == 40
    assert result["metrics"]["failed"] == 1
    assert result["cases"][0]["category"] == "provider"
    assert "private" not in published
    assert len(list(private.glob("*/evidence.json"))) == 1
