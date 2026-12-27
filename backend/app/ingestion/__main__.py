"""Run from backend with python -m app.ingestion --source official."""

import argparse
import json
from dataclasses import asdict
from pathlib import Path

from sqlalchemy import create_engine
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.core.config import ROOT, Settings
from app.ingestion.loader import import_catalogue


def main() -> int:
    parser = argparse.ArgumentParser(description="Seed a migrated Twiggy Genie PostgreSQL database")
    parser.add_argument("--source", choices=("official", "fixture"), required=True)
    parser.add_argument("--format", choices=("json", "csv"), default="json")
    parser.add_argument("--directory", type=Path, help="Directory containing both catalogue files")
    args = parser.parse_args()
    if args.source == "fixture" and not args.directory:
        parser.error("Supply --directory when importing development fixtures")
    directory = args.directory or ROOT / "data" / "twiggy_genie_v1"
    url = Settings().database_url
    if not url:
        parser.error("Configure POSTGRES_PASSWORD in the root .env first")
    engine = create_engine(
        url,
        hide_parameters=True,
        connect_args={
            "connect_timeout": 5,
            "options": "-c lock_timeout=10000 -c statement_timeout=60000",
        },
    )
    try:
        with Session(engine) as db, db.begin():
            report = import_catalogue(db, directory, source=args.source, file_format=args.format)
    except SQLAlchemyError as exc:
        # Never print parameters, connection details, or verbiage embedded in the data.
        print(
            json.dumps(
                {
                    "committed": False,
                    "error": type(exc).__name__,
                    "hint": "Check PostgreSQL connectivity and alembic current.",
                }
            )
        )
        return 1
    finally:
        engine.dispose()
    print(json.dumps({"committed": not report.errors, **asdict(report)}, indent=2))
    return 1 if report.errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
