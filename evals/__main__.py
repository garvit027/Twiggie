"""From the project root, use uv run --project backend --locked python -m evals."""

import argparse
import hashlib
import json
import subprocess
import sys
from pathlib import Path

# The API is run from source and has no installable distribution.
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from app.core.config import ROOT
from app.ingestion.loader import OFFICIAL_V1
from evals.exercise import exercise
from evals.grading import grade
from evals.report import PUBLIC, evidence, project, public_files, table, write
from evals.session import DATA, MODES, PRIVATE, SetupError, service


def bundle():
    rows = []
    digest = hashlib.sha256()
    for name in ("intents.json", "dishes.json", "restaurants.json"):
        data = (DATA / name).read_bytes()
        if hashlib.sha256(data).hexdigest() != OFFICIAL_V1[name]:
            raise SystemExit(f"Changed official file: {name}")
        digest.update(data)
        rows.append(json.loads(data))
    cases, dishes, shops = rows
    return (
        cases,
        {i["id"]: i for i in dishes},
        {i["id"]: i for i in shops},
        digest.hexdigest(),
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--mode",
        choices=MODES,
        default="local",
        help="Use the built-in parser by default or a self-hosted planner.",
    )
    parser.add_argument("--ids", type=int, nargs="+", choices=range(1, 41), metavar="N")
    parser.add_argument(
        "--publish",
        action="store_true",
        help="Refresh the local dashboard files after a complete run",
    )
    parser.add_argument("--strict", action="store_true", help="Exit 1 if any task fails")
    args = parser.parse_args()
    if args.publish and args.ids:
        parser.error("Keep partial runs private. Omit --ids to refresh the dashboard.")
    try:
        cases, dishes, shops, digest = bundle()
    except OSError:
        parser.error("Provide the three official v1 JSON files in data/twiggy_genie_v1")
    revision = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    records = []
    seen = set()
    try:
        with service(args.mode) as (client, state):
            model = state.provider.model if args.mode != "local" else None
            for case in cases:
                if args.ids and case["id"] not in args.ids:
                    continue
                record = exercise(client, state, case, seen)
                category = grade(record, dishes, shops)
                records.append(record)
                print(
                    f"#{case['id']:02} {category} ({record['latency_ms']} ms)",
                    flush=True,
                )
    except SetupError as exc:
        parser.error(str(exc))
    report = project(records, args.mode, model, digest, revision)
    directory = PRIVATE / (report.generated_at.replace(":", "-") + "-" + args.mode)
    directory.mkdir(parents=True, mode=0o700)
    files = public_files(report, records)
    write(directory, {**files, "evidence.json": evidence(report, records)})
    if args.publish:
        write(PUBLIC, files)
    print(table(report))
    print(f"Local evidence in {directory.relative_to(ROOT)}")
    return int(bool(report.metrics.violations or (args.strict and report.metrics.failed)))


if __name__ == "__main__":
    sys.exit(main())
