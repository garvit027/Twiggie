"""Validate a complete pair of catalogue files before writing any rows."""

import hashlib
import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.ingestion.records import DishRecord, RestaurantRecord, read_records
from app.ingestion.store import write_catalogue
from app.models.catalog import Dish, Restaurant

# Byte-level provenance of the inspected competition bundle. Never infer provenance from IDs.
OFFICIAL_V1 = {
    "restaurants.json": "4b5456c2fc5d90e8f641a93bf0ed376503597e3eab25f3b7b5b1142235eaed08",
    "restaurants.csv": "49dd90a100c5cab710b88e5e828d7276fa050f7d9f3ebf842f0caca1d6814dd8",
    "dishes.json": "c83e1dea36bc499cc46e5b01205694a7c3315d16720ab6caea08b3ed15b15c23",
    "dishes.csv": "ed8fe10bc0f576be5444e81fe093d5c9e68ee53c09640669550bb54640b92f95",
    "intents.json": "9135aee90a94cc974c912253203610d96d07e3c94f9afa4b1b42bd012df0a2bc",
}


@dataclass
class Counts:
    received: int = 0
    imported: int = 0
    skipped: int = 0
    invalid: int = 0
    duplicates: int = 0


@dataclass
class ImportReport:
    source: str
    file_format: str
    restaurants: Counts = field(default_factory=Counts)
    dishes: Counts = field(default_factory=Counts)
    intents_verified: int = 0
    errors: list[str] = field(default_factory=list)


def _read[T: (RestaurantRecord, DishRecord)](
    path: Path, model: type[T], counts: Counts, report: ImportReport
) -> dict[str, T]:
    expected = OFFICIAL_V1[path.name] if report.source == "official" else None
    errors = report.errors
    records: dict[str, T] = {}
    try:
        for row, record, reason in read_records(path, model, expected_sha256=expected):
            counts.received += 1
            if record is not None and record.id in records:
                counts.duplicates += 1
                if records[record.id] == record:
                    continue
                reason = "conflicting duplicate ID"
            if reason or record is None:
                counts.invalid += 1
                errors.append(f"{path.name} row {row}: {reason}")
            else:
                records[record.id] = record
        if not records and not counts.invalid:
            errors.append(f"{path.name}: empty catalogue")
    except OSError:
        errors.append(f"{path.name}: missing or unreadable file")
    except ValueError as exc:
        errors.append(f"{path.name}: {exc}")
    return records


def _verify_intents(directory: Path, report: ImportReport) -> None:
    try:
        content = (directory / "intents.json").read_bytes()
    except OSError:
        report.errors.append("intents.json: missing or unreadable file")
        return
    if hashlib.sha256(content).hexdigest() != OFFICIAL_V1["intents.json"]:
        report.errors.append("intents.json: not the inspected official v1 file")
        return
    report.intents_verified = len(json.loads(content))


def import_catalogue(
    db: Session,
    directory: Path,
    *,
    source: Literal["official", "fixture"],
    file_format: Literal["json", "csv"],
) -> ImportReport:
    """Import in the caller's transaction. Row errors reject the entire submitted batch."""
    if source not in ("official", "fixture") or file_format not in ("json", "csv"):
        raise ValueError("Unsupported source or catalogue format")
    report = ImportReport(source, file_format)
    restaurants = _read(
        directory / f"restaurants.{file_format}",
        RestaurantRecord,
        report.restaurants,
        report,
    )
    dishes = _read(directory / f"dishes.{file_format}", DishRecord, report.dishes, report)
    if source == "official":
        _verify_intents(directory, report)

    # A failed restaurant file should not generate thousands of spurious orphan errors.
    if not report.errors:
        for dish in dishes.values():
            if dish.restaurant_id not in restaurants:
                report.dishes.invalid += 1
                report.errors.append(f"Dish {dish.id}: restaurant absent from submitted catalogue")

    if not report.errors:
        db.flush()
        # Serialize catalogue writers between checking source ownership and updating mappings.
        db.execute(text("SELECT pg_advisory_xact_lock(hashtext('twiggy.catalogue'))"))
        conflicts = db.scalars(
            select(Restaurant.id).where(Restaurant.id.in_(restaurants), Restaurant.source != source)
        )
        for identifier in conflicts:
            report.restaurants.invalid += 1
            report.errors.append(f"Restaurant {identifier}: ID belongs to a different source")
        for identifier, owner in db.execute(
            select(Dish.id, Dish.restaurant_id).where(Dish.id.in_(dishes))
        ):
            if dishes[identifier].restaurant_id != owner:
                report.dishes.invalid += 1
                report.errors.append(f"Dish {identifier}: cannot change parent restaurant")

    if not report.errors:
        report.restaurants.imported, report.dishes.imported = write_catalogue(
            db, restaurants, dishes, source
        )

        # Core upserts do not synchronize already-loaded ORM objects in the caller's session.
        if report.restaurants.imported or report.dishes.imported:
            db.expire_all()

    # On an aborted batch, valid rows are skipped. Duplicate counts are diagnostic.
    for counts in (report.restaurants, report.dishes):
        counts.skipped = counts.received - counts.imported - counts.invalid
    return report
