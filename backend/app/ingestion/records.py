"""Parse the v1 catalogue formats into equivalent validated rows, without database writes."""

import csv
import hashlib
import io
import json
import re
from collections.abc import Iterator
from datetime import time
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Annotated, Literal, Self

from pydantic import (
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    ValidationError,
    ValidationInfo,
    field_validator,
    model_validator,
)

_DIETS = {
    "veg": "veg",
    "vegetarian": "veg",
    "egg": "egg",
    "eggs": "egg",
    "eggetarian": "egg",
    "nonveg": "nonveg",
    "non_veg": "nonveg",
    "nonvegetarian": "nonveg",
    "non_vegetarian": "nonveg",
}
_ALLERGENS = {
    "dairy": "dairy",
    "milk": "dairy",
    "egg": "egg",
    "eggs": "egg",
    "gluten": "gluten",
    "peanut": "peanut",
    "peanuts": "peanut",
    "groundnut": "peanut",
    "groundnuts": "peanut",
    "tree_nut": "tree_nut",
    "tree_nuts": "tree_nut",
    "shellfish": "shellfish",
    "soy": "soy",
    "soya": "soy",
    "soybean": "soy",
    "soybeans": "soy",
}


def _canonical(value: str, aliases: dict[str, str]) -> str:
    key = re.sub(r"[\s_-]+", "_", value.strip().casefold())
    if key not in aliases:
        raise ValueError("unrecognized category")
    return aliases[key]


def _decimal(value: object, info: ValidationInfo) -> Decimal:
    if type(value) is int:
        return Decimal(value)
    if (
        info.context == "csv"
        and isinstance(value, str)
        and re.fullmatch(r"-?[0-9]+(?:\.[0-9]+)?", value)
    ):
        return Decimal(value)
    if isinstance(value, Decimal) and value.is_finite():
        return value
    raise ValueError("expected a finite number")


def _integer(value: object, info: ValidationInfo) -> object:
    if info.context == "csv" and isinstance(value, str) and re.fullmatch("[0-9]+", value):
        return int(value)
    return value


def _boolean(value: object, info: ValidationInfo) -> object:
    if info.context == "csv" and isinstance(value, str):
        return {"true": True, "false": False}.get(value.casefold(), value)
    return value


Identifier = Annotated[str, Field(pattern=r"^[a-zA-Z0-9][a-zA-Z0-9_.-]{0,63}$")]
Number = Annotated[Decimal, BeforeValidator(_decimal)]
Integer = Annotated[int, BeforeValidator(_integer)]
Boolean = Annotated[bool, BeforeValidator(_boolean)]


class _Record(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, hide_input_in_errors=True)

    id: Identifier
    name: str = Field(max_length=200)
    rating: Number = Field(ge=0, le=5, decimal_places=2)

    @field_validator("*", mode="before")
    @classmethod
    def valid_text(cls, value: object) -> object:
        if isinstance(value, str) and (
            not value.strip() or re.search(r"[\x00\ud800-\udfff]", value)
        ):
            raise ValueError("empty or invalid text")
        return value


class RestaurantRecord(_Record):
    city: str = Field(max_length=100)
    cuisine: str = Field(max_length=100)
    description: str
    lat: Number = Field(ge=-90, le=90, decimal_places=7)
    lng: Number = Field(ge=-180, le=180, decimal_places=7)
    opens_at: time = Field(validation_alias="open_hours")
    closes_at: time = Field(validation_alias="open_hours")
    is_open: Boolean
    price_band: Integer = Field(ge=1, le=4)

    @field_validator("city", "cuisine", mode="before")
    @classmethod
    def normalize_label(cls, value: object) -> object:
        if not isinstance(value, str):
            return value
        return " ".join(value.split()).title()

    @field_validator("opens_at", "closes_at", mode="before")
    @classmethod
    def split_interval(cls, value: object, info: ValidationInfo) -> time:
        if not isinstance(value, str) or not re.fullmatch(
            r"[0-9]{2}:[0-9]{2}-[0-9]{2}:[0-9]{2}", value
        ):
            raise ValueError("expected HH:MM-HH:MM")
        start, end = value.split("-")
        if start == end:
            raise ValueError("ambiguous opening interval")
        return time.fromisoformat(start if info.field_name == "opens_at" else end)


class DishRecord(_Record):
    restaurant_id: Identifier
    veg_type: Literal["veg", "egg", "nonveg"]
    jain_friendly: Boolean
    spice_level: Integer = Field(ge=0, le=5)
    allergens: list[str]
    price_paise: int = Field(validation_alias="price", gt=0, le=2**63 - 1)
    prep_minutes: Integer = Field(gt=0, le=2**31 - 1)

    @field_validator("veg_type", mode="before")
    @classmethod
    def normalize_diet(cls, value: object) -> object:
        return _canonical(value, _DIETS) if isinstance(value, str) else value

    @field_validator("allergens", mode="before")
    @classmethod
    def parse_allergens(cls, value: object, info: ValidationInfo) -> object:
        # Only an explicitly empty CSV cell matched [] in the paired v1 JSON.
        if info.context == "csv" and isinstance(value, str):
            return value.split(";") if value else []
        return value

    @field_validator("allergens")
    @classmethod
    def normalize_allergens(cls, values: list[str]) -> list[str]:
        return sorted({_canonical(value, _ALLERGENS) for value in values})

    @field_validator("price_paise", mode="before")
    @classmethod
    def rupees_to_paise(cls, value: object, info: ValidationInfo) -> int:
        rupees = _decimal(value, info)
        # Check before multiplying so excessive precision never rounds to a valid price.
        if not 0 < rupees <= Decimal("92233720368547758.07") or rupees != rupees.quantize(
            Decimal("0.01")
        ):
            raise ValueError("expected an exact positive number of paise")
        return int(rupees * 100)

    @model_validator(mode="after")
    def consistent_diet(self) -> Self:
        if self.jain_friendly and self.veg_type != "veg":
            raise ValueError("inconsistent Jain flag")
        return self


_DUPLICATE = object()


def _unique_fields(pairs: list[tuple[str, object]]) -> object:
    # json.load otherwise silently overwrites an earlier value, including safety fields.
    row = dict(pairs)
    return row if len(row) == len(pairs) else _DUPLICATE


def _rows(
    path: Path, model: type[_Record], expected_sha256: str | None
) -> Iterator[tuple[int, object]]:
    # Parse the same bytes we verified, even if a source file gets replaced during import.
    content = path.read_bytes()
    if expected_sha256 is not None and hashlib.sha256(content).hexdigest() != expected_sha256:
        raise ValueError("not the inspected official v1 file")
    with io.StringIO(content.decode("utf-8-sig"), newline="") as source:
        if path.suffix.lower() == ".json":
            rows = json.load(source, parse_float=Decimal, object_pairs_hook=_unique_fields)
            if not isinstance(rows, list):
                raise ValueError("expected a JSON array")
            yield from enumerate(rows, start=1)
        elif path.suffix.lower() == ".csv":
            reader = csv.reader(source, strict=True)
            header = next(reader, [])
            if not header or not all(header) or len(header) != len(set(header)):
                raise ValueError("missing or duplicate CSV headers")
            expected = {field.validation_alias or key for key, field in model.model_fields.items()}
            if missing := expected.difference(header):
                raise ValueError("missing CSV headers: " + ", ".join(sorted(missing)))
            if set(header) != expected:
                raise ValueError("unexpected CSV headers")
            for number, row in enumerate(reader, start=2):
                yield (
                    number,
                    dict(zip(header, row, strict=True)) if len(row) == len(header) else None,
                )
        else:
            raise ValueError("expected a JSON or CSV file")


def read_records[T: _Record](
    path: Path, model: type[T], *, expected_sha256: str | None = None
) -> Iterator[tuple[int, T | None, str | None]]:
    """Yield one outcome per logical row. Structural errors abort the file."""
    source = path.suffix.lower().lstrip(".")
    try:
        for number, row in _rows(path, model, expected_sha256):
            if row is _DUPLICATE:
                yield number, None, "duplicate JSON field"
                continue
            if not isinstance(row, dict):
                yield (
                    number,
                    None,
                    "CSV column count mismatch" if source == "csv" else "expected an object",
                )
                continue
            try:
                record = model.model_validate(row, context=source)
            except ValidationError as exc:
                # Do not echo descriptions, arbitrary keys or other untrusted input in reports.
                error = exc.errors(include_input=False, include_context=False, include_url=False)[0]
                if error["type"] == "extra_forbidden":
                    reason = "unexpected field"
                else:
                    field = error["loc"][0] if error["loc"] else "record"
                    reason = f"{field}: {error['type']}"
                yield number, None, reason
            else:
                yield number, record, None
    except (UnicodeError, csv.Error, json.JSONDecodeError, InvalidOperation, RecursionError):
        raise ValueError("malformed catalogue file") from None
