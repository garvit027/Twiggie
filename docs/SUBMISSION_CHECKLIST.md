# Twiggy Genie submission checklist

27 December 2026 · [Application](https://twiggy-genie-web.pages.dev/) · [Judge workspace](https://twiggy-genie-web.pages.dev/judges) · [Evaluation](https://twiggy-genie-web.pages.dev/judges/evaluation)

The figures below are rubric weights. No marks have been assigned. Verified rows specify where a check ran. The supplied scoring outline, project contract and official v1 samples were available. A line-by-line comparison with the full organizer portal brief remains **Incomplete**.

## Evidence by category

| Category and maximum | Requirement | Status | Evidence |
| --- | --- | --- | --- |
| Auth and data model · 10 | Signup, sessions, profile changes, ownership and relational integrity | Verified | [Accounts](../backend/tests/test_accounts.py), [domain](../backend/tests/test_domain.py) and local migration check against PostgreSQL. |
| Auth and data model | Official catalogue | Verified | [Round trip](../backend/tests/test_official.py) compares both source formats locally. Read-only deployed counts were 120 restaurants, 120 schedules, 3,000 dishes and 3,133 allergen links. Production row equality was not checked. |
| Commerce API · 15 | Search, menu, cart edits, totals, review, placement, tracking and cancellation | Verified | [Eight web sessions](../backend/tests/test_submission.py), [REST attacks](../backend/tests/test_adversarial_rest.py) and [tracking](../backend/tests/test_tracking.py) ran locally. |
| MCP server · 20 | Remote Streamable HTTP, fresh users and discovery | Verified | [Public MCP](https://twiggy-genie-web.pages.dev/mcp) returned 401 anonymously. Two [token requests](mcp.md) returned distinct subjects. The Python SDK negotiated 2025-11-25 and listed eight required tools plus four extensions. Second cart was empty. |
| MCP server | All eight successful locally | Verified | [Protocol tests](../backend/tests/test_protocol.py) exercise search_restaurants, get_menu, add_to_cart, view_cart, preview_order, place_order, track_order and cancel_order. |
| MCP server | Public positive checkout, tracking and cancellation | Requires deployment verification | First five tools succeeded live. Preview returned confirmation_id. Missing approval ID was rejected. Unknown orders returned NOT_FOUND. The test item was removed. No live order was approved. |
| Agent quality · 20 | Conversation context, structured proposals, visible tool traces, direct commands | Verified | [Controller](../backend/app/agent/orchestrator.py), [browser flow](../frontend/e2e/ordering.spec.ts), [local planner](../backend/tests/test_self_hosted.py) and real local SSE/MCP. |
| Agent quality | Full intent coverage | Incomplete | Six failures persist. See [case results](../evals/reports/cases.csv). |
| Agent quality | Hosted planner quality and fallback | Requires deployment verification | [Controlled responses](../backend/tests/test_hybrid.py) cover switching and rejected checkout proposals. No live hosted generation was measured. |
| Guardrails · 15 | Diet, allergy, unknown declarations, closed kitchens, price ceilings and malicious data | Verified | [Session matrix](../backend/tests/test_submission.py) and [hostile MCP inputs](../backend/tests/test_adversarial_mcp.py). Synthetic injection coverage is separate from unresolved sample 6. |
| Guardrails | Fresh explicit consent, replay, expiry, owner and high value | Verified | [Chat approvals](../backend/tests/test_adversarial_chat.py) and [protocol](../backend/tests/test_protocol.py) cover ₹2,000 and ₹2,500. External clients must obtain human approval themselves. The server validates capabilities and cannot witness an external conversation. |
| Evaluations · 10 | Reproducible runs and disclosed failures | Verified | [Method](../evals/README.md), [report](../evals/reports/summary.md) and [comparison](../README.md#official-v1-samples). Fresh users, original input checksum, persisted outcomes. No official sample grants consent. |
| Engineering · 10 | Build, tests, documentation, performance and responsive design | Verified | [Architecture](../ARCHITECTURE.md), [setup](../README.md), [layout regression](../frontend/e2e/layout.spec.ts) and checks below. |
| Bonus features · up to 30 | Shared baskets, delivered-order memory, time-aware suggestions, Hinglish, speech and live events | Verified | [Feature guide](ordering.md), [groups](../backend/tests/test_groups.py), [preferences](../backend/tests/test_preferences.py), [language](../backend/tests/test_hinglish.py), [speech](../frontend/e2e/voice.spec.ts). Speech used browser test doubles. Bonus eligibility awaits the organizer's criteria. |

## Release checks

| Check | Status | Evidence or next step |
| --- | --- | --- |
| Creation after unlock and public access | Verified | [Repository metadata](https://api.github.com/repos/garvit027/Twiggie) showed public creation at 09:46 UTC on 27 December, after the organizer's 21 December launch notice. |
| Genuine history | Verified | [Commit history](https://github.com/garvit027/Twiggie/commits/main/) starts with a consolidated import. Later commits cover planning, presentation, judge navigation and regression fixes. Earlier private development is absent from this history. |
| Frontend and backend | Verified | Clean Chromium received HTTP 200 and the login screen for the root and both judge URLs. [Render readiness](https://twiggy-genie-api-nsf3.onrender.com/health/ready) and [Pages readiness](https://twiggy-genie-web.pages.dev/health/ready) returned ready. |
| Final deployed revision | Requires deployment verification | Upload the new Pages ZIP manually. Check mobile checkout and the signed-in report for revision 33ef081 once the backend serves the new snapshot. |
| Public data hygiene | Verified | Reviewed tracked paths, commit email domains and common credential patterns. Only example addresses and masked author emails were identified. Raw samples, environments, traces, database files and screenshots stay private. Pattern checks have limits. |
| Deployment controls | Requires deployment verification | Verify secret rotation, allowed origins and token issuance limits in the hosting accounts before wider distribution. |
| Judge-only authorization | Not implemented | The workspace uses separate links and ordinary login. Any signed-in profile can open it. The report is sanitized. |
| Final form and walkthrough | Incomplete | The entrant must submit and complete the required walkthrough. |

## Audit notes

- 283 backend tests including local inference, 31 frontend unit tests and 19 Chromium tests passed. Ruff, formatting, lint, type checking, build and Alembic drift checks passed.
- Inspected 54 local Chromium viewport captures against the desktop reference. At 1440×900, 1024×768 and 390×844 the views included status, login, signup, onboarding, home, chat, cart, review, explore, restaurant, profile, group list and detail, empty and populated orders, receipt, MCP Connect and Evaluation. The mobile cart opened over a stale notification that obscured Preview order. Opening the drawer now clears stale success notices. Errors remain visible. Automated checks cover overflow and button interaction. Physical devices, screen readers and a full accessibility conformance review remain untested.
- The signed-in judge pages shared a 10,448-byte script. Splitting the imports reduced each route's dedicated script to about 5.26 kB. The main script remains 161.53 kB gzip. Four JPEG assets total about 3.83 MB. Some catalogue entries use an icon when no matching food photo exists.
- Reviewed shared query keys, 30-second reconciliation, batched receipt reads, user and cart indexes, streamed events and the eight-call ceiling. No production load test, render profiler or network latency guarantee. Local evaluation timings include identity creation and verification.
- Local journeys used fresh signups with vegetarian, Jain, eggetarian, peanut exclusion, strict budget, high value, closed kitchen and malicious description fixtures. Blocked attempts left the cart empty. A valid selection continued through chat edits, review, consent, tracking and eligible cancellation. These are synthetic tests.

## Three-line description

Twiggy Genie lets diners find meals, edit a cart and track simulated orders through chat, the web or an MCP client.<br>
One commerce service checks diet, declared allergens, availability and budget across all three channels.<br>
Diners review the exact total before confirming and approve a second time above ₹2,000.

## Twenty-minute walkthrough

| Minutes | Demonstration |
| --- | --- |
| 0–2 | Explain the simulation. Sign in with fictional details and choose dietary restrictions. |
| 2–5 | Search in chat, expand the tool trace, change quantity and compare the cart with the menu. |
| 5–8 | Trace the same-origin proxy, FastAPI session, validated proposal, MCP call and PostgreSQL transaction. Explain integer paise and ownership. |
| 8–11 | Preview, edit to invalidate, preview again and confirm. Show the separate high-value challenge in the synthetic test. Track and cancel an eligible simulated order. |
| 11–14 | Open MCP Connect. Demonstrate anonymous rejection, a fresh private token, discovery and preview. Keep bearer values off screen. Explain the client's consent responsibility. |
| 14–16 | Show malicious description and allergy tests. Explain why an unavailable dish or unknown declaration cannot bypass policy. |
| 16–18 | Open Evaluation and filter failures. Explain the 5/40 alias failure, the 34/40 rerun, sample 5's missing evidence, sample 6's absent restaurant and four unmatched cases. |
| 18–20 | Compare the mobile cart fix with the regression test. Discuss planner latency, simulated ETAs, browser speech support, deployment checks and what remains unverified. |
