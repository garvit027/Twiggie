from pathlib import Path
from secrets import token_urlsafe

import pytest
from pydantic import ValidationError

from app.core.config import Settings


def test_config_reads_env_file_and_prefers_process_overrides(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    password = token_urlsafe() + "@:/%?"
    env = tmp_path / ".env"
    env.write_text(
        f"POSTGRES_PASSWORD={password}\nPOSTGRES_PORT=5432\nOTHER_SETTING=unused\n",
        encoding="utf-8",
    )
    monkeypatch.delenv("POSTGRES_PASSWORD", raising=False)
    monkeypatch.setenv("POSTGRES_PORT", "5433")

    settings = Settings(_env_file=env)
    url = settings.database_url
    assert url is not None
    assert url.drivername == "postgresql+psycopg"
    assert url.password == password
    assert url.port == 5433
    assert password not in repr(settings)
    assert password not in str(url)


@pytest.mark.parametrize("port", [0, 65536])
def test_invalid_postgres_port_is_rejected(port: int) -> None:
    with pytest.raises(ValidationError, match="postgres_port"):
        Settings(_env_file=None, postgres_port=port)
