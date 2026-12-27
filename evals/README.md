# Evaluate Genie with the official v1 samples

Use the [project setup](../README.md) and a local PostgreSQL role with permission to create schemas. Place authorized, unchanged copies of `intents.json`, `dishes.json` and `restaurants.json` in `data/twiggy_genie_v1/`. Run from a committed checkout at the repository root.

```sh
uv run --project backend --locked python -m evals --mode local --publish
uv run --project backend --locked python -m evals --mode self_hosted --ids 1 2
```

- The default `local` mode uses the built-in parser. For `self_hosted`, configure and start your own planner first. Each run uses a single mode, independent of the web app setting.
- Omit `--ids` to run all 40 samples. Add `--strict` to return a nonzero status for any failed task. Setup errors and observed constraint violations always return a nonzero status.
- The `--publish` flag refreshes the signed-in dashboard after a full run. It writes filtered JSON, CSV and Markdown files to `evals/reports/` on this machine. Keep the private inputs and detailed evidence in `.local/evals/` out of Git. Evidence includes original requests, tool events and state checks.

## What the runner checks

The runner verifies the three input files by checksum, seeds a disposable PostgreSQL schema and starts the application on loopback. Each sample gets a fresh identity through `POST /api/eval/token`. Missing budgets use the API ceiling of ₹1,000,000,000 as a simulation default.

The original request goes through streaming chat. The runner records real MCP calls and compares the resulting cart, order and confirmation state against HTTP responses and PostgreSQL. For purchase requests, scripted follow-ups may select the first displayed dish and request a preview. The runner never supplies approval.

The [scorer](grading.py) interprets the supplied expectations independently. It checks catalogue attributes, restrictions, totals, availability, ETA and confirmation evidence. This local rubric treats unresolved expectations as failures. Synthetic regression, protocol and REST tests are separate.

## Reading a report

Rates use all executed cases. Each case counts at most once toward the violation rate. Call counts include failed tools. Latency covers identity creation, chat turns and verification, with nearest-rank percentiles. Token totals require complete usage events. Hosting cost is unmeasured. Reports omit private model names.
