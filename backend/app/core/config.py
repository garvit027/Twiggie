from pathlib import Path
from typing import Annotated, Literal

from pydantic import AfterValidator, Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy import URL

from app.core.loopback import validate_base_url

ROOT = Path(__file__).resolve().parents[3]


def public_model(provider: str, model: str | None) -> None:
    """Keep operator-specific model names out of status and published reports."""
    return None


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=ROOT / ".env", env_file_encoding="utf-8", extra="ignore", hide_input_in_errors=True
    )

    ai_provider: Literal["local", "self_hosted", "hybrid"] = "local"
    primary_url: str = ""
    primary_model: str = ""
    primary_key: SecretStr | None = None
    fallback_url: str = ""
    fallback_model: str = ""
    fallback_key: SecretStr | None = None
    planner_base_url: Annotated[str, AfterValidator(validate_base_url)] = "http://127.0.0.1:11434"
    genie_mcp_url: str = "http://127.0.0.1:8000/mcp"
    mcp_origins: str = "http://localhost:6274,http://127.0.0.1:6274"
    simulator_step_seconds: float = Field(default=30, ge=0, le=86400)
    jwt_secret: SecretStr | None = Field(default=None, min_length=32)
    postgres_host: str = Field(default="127.0.0.1", min_length=1)
    postgres_port: int = Field(default=5432, ge=1, le=65535)
    postgres_db: str = Field(default="twiggy", min_length=1)
    postgres_user: str = Field(default="twiggy", min_length=1)
    postgres_password: SecretStr | None = None

    @property
    def selected_provider(self) -> str:
        return self.ai_provider

    @property
    def database_url(self) -> URL | None:
        if not self.postgres_password:
            return None
        return URL.create(
            "postgresql+psycopg",
            username=self.postgres_user,
            password=self.postgres_password.get_secret_value(),
            host=self.postgres_host,
            port=self.postgres_port,
            database=self.postgres_db,
        )
