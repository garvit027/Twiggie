from secrets import token_urlsafe
from unittest.mock import MagicMock, patch

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import Engine
from sqlalchemy.exc import OperationalError

from app.core.config import Settings
from app.main import create_app


@pytest.mark.parametrize("password", [None, SecretStr("")])
def test_missing_credentials_leave_api_live_but_unready(password: SecretStr | None) -> None:
    settings = Settings(_env_file=None, postgres_password=password)
    with TestClient(create_app(settings)) as client:
        live = client.get("/health")
        ready = client.get("/health/ready")

    assert live.status_code == 200
    assert live.json() == {"status": "ok"}
    assert ready.status_code == 503
    assert ready.json() == {"status": "unavailable"}


def test_readiness_rechecks_after_failure_and_disposes_engine() -> None:
    settings = Settings(_env_file=None, postgres_password=SecretStr(token_urlsafe()))
    engine = MagicMock(spec=Engine)
    connection = MagicMock()
    connection.__enter__.return_value.scalar.return_value = 1
    engine.connect.side_effect = [OperationalError(None, None, Exception("private")), connection]

    with (
        patch("app.main.create_app_engine", return_value=engine),
        TestClient(create_app(settings)) as client,
    ):
        assert client.get("/health").status_code == 200
        engine.connect.assert_not_called()
        failure = client.get("/health/ready")
        assert failure.status_code == 503
        assert failure.json() == {"status": "unavailable"}
        assert "private" not in failure.text

        recovery = client.get("/health/ready")
        assert recovery.status_code == 200
        assert recovery.json() == {"status": "ready"}

    engine.dispose.assert_called_once_with()


@pytest.mark.integration
def test_readiness_against_postgresql() -> None:
    with TestClient(create_app()) as client:
        response = client.get("/health/ready")
    assert response.status_code == 200, "Check POSTGRES_* settings and start PostgreSQL"
    assert response.json() == {"status": "ready"}
