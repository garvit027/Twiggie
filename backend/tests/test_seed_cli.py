"""CLI boundary checks run without a live database or private catalogue."""

import json
import sys
from pathlib import Path
from secrets import token_hex

import pytest

from app.ingestion.__main__ import main


def test_invalid_input_returns_nonzero_and_summary(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture
) -> None:
    monkeypatch.setenv("POSTGRES_PASSWORD", token_hex(16))
    (tmp_path / "restaurants.json").write_text('[{"name": "private description"}]')
    (tmp_path / "dishes.json").write_text("[null]")
    monkeypatch.setattr(sys, "argv", ["seed", "--source", "fixture", "--directory", str(tmp_path)])
    assert main() == 1
    output = capsys.readouterr().out
    assert "private description" not in output
    report = json.loads(output)
    assert not report["committed"]
    for name in ("restaurants", "dishes"):
        assert report[name]["invalid"] == 1
        assert report[name]["imported"] == report[name]["skipped"] == 0


def test_missing_and_modified_official_files_are_rejected(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture
) -> None:
    monkeypatch.setenv("POSTGRES_PASSWORD", token_hex(16))
    (tmp_path / "intents.json").write_bytes(b"[]")
    monkeypatch.setattr(sys, "argv", ["seed", "--source", "official", "--directory", str(tmp_path)])
    assert main() == 1
    report = json.loads(capsys.readouterr().out)
    assert not report["committed"] and report["intents_verified"] == 0
    assert len(report["errors"]) == 3
    assert (tmp_path / "intents.json").read_bytes() == b"[]"
