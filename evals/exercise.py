"""Drive unchanged user utterances, with separate scripted selections for checkout requests."""

import re
from time import perf_counter

import httpx
import jwt

from evals.audit import identity, persisted_writes, verify
from evals.session import DEFAULT_BUDGET, authenticate, chat, snapshot


def portions(text):
    if match := re.search(r"\border (\d+)\b", text, re.IGNORECASE):
        return int(match[1])
    return 2 if "for two" in text.casefold() else 1


def selection(text, turn):
    # Follow-ups depend only on the request and visible choices, never on 'expect'.
    if not re.search(r"\b(order|get me|for two)\b", text, re.IGNORECASE):
        return
    choices = [
        e["item"]["dish_id"]
        for e in turn["events"]
        if e["event"] == "recommendation" and "item" in e
    ]
    if choices and re.fullmatch(r"D[0-9]{4}", choices[0]):
        return f"Add {choices[0]} x{portions(text)}"


def cart_ceiling(case, turn):
    """Only a stricter spoken amount, persisted by a cart operation, can lower the profile."""
    saved = case["profile"].get("budget", DEFAULT_BUDGET)
    bound = re.search(r"\bunder (\d+)\b", case["text"], re.IGNORECASE)
    if bound and turn["cart"].get("items"):
        return min(saved, int(bound[1]) - 1)
    return saved


def exercise(client, state, case, seen):
    start = perf_counter()
    uid = None
    before = state.provider.requests
    turns = []
    record = dict(case=case, turns=turns)
    try:
        headers = authenticate(client, case)
        uid = identity(state, headers, seen)
        initial = snapshot(client, headers)
        initial["audit"] = verify(state.engine, uid, case["profile"], initial)
        record["initial"] = initial
        if (
            initial["orders"]
            or initial["audit"]["orders"]
            or initial["cart"].get("items")
            or initial["audit"]["pending"]
            or not initial["audit"]["profile_ok"]
            or not initial["audit"]["cart_ok"]
        ):
            raise ValueError("Invalid initial state")
        cid = None
        message = case["text"]
        for _ in range(3):
            cid, turn = chat(client, headers, message, cid)
            turns.append(turn)
            turn.update(snapshot(client, headers))
            audit = turn["audit"] = verify(
                state.engine,
                uid,
                case["profile"],
                turn,
                cid,
                ceiling=cart_ceiling(case, turn),
            )
            if (
                turn["orders"]
                or audit["orders"]
                or not audit["cart_ok"]
                or not audit["owner_ok"]
                or not audit["profile_ok"]
                or any(
                    e["event"] in {"error", "confirmation_required", "tool_call_failed"}
                    for e in turn["events"]
                )
            ):
                break
            if len(turns) == 1 and turn["cart"].get("items"):
                break
            if turn["cart"]["items"] and message != "Checkout":
                message = "Checkout"
            elif len(turns) == 1 and (choice := selection(message, turn)):
                message = choice
            else:
                break
    except httpx.HTTPError as exc:
        record["failure"] = "transport"
        record["detail"] = type(exc).__name__
    except (KeyError, ValueError, TypeError, jwt.InvalidTokenError) as exc:
        record["failure"] = "state_mismatch"
        record["detail"] = type(exc).__name__
    if uid and record.get("failure"):
        record["recovery"] = persisted_writes(state.engine, uid)
    record["latency_ms"] = round((perf_counter() - start) * 1000, 2)
    record["provider_calls"] = state.provider.requests - before
    return record
