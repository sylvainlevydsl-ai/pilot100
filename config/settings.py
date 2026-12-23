"""
Security baseline (Mission Order §8): every credential comes from an
environment variable or a secrets manager — never from a file checked into
git, never typed in chat, never hard-coded. This module only *reads* env
vars; it never writes, logs, or prints a secret value.

Phase 1 uses `.env` loaded by the shell (see scripts/init_db.sh and
README.md) rather than a cloud secrets manager — acceptable for a pilot per
§8 ("environment variables or a secrets manager"), revisit before any
production scale-up.
"""
from __future__ import annotations

from decimal import Decimal
from pathlib import Path

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=None,  # loading is explicit (scripts/init_db.sh exports first); avoids a
        # library silently reading a stray .env from an unexpected cwd
        extra="ignore",
    )

    # --- Database ---
    pilot100_db_dsn: str = Field(..., alias="PILOT100_DB_DSN")

    # --- Providers (SecretStr: never rendered in repr/logs/tracebacks) ---
    anthropic_api_key: SecretStr | None = Field(None, alias="ANTHROPIC_API_KEY")
    openai_api_key: SecretStr | None = Field(None, alias="OPENAI_API_KEY")
    together_api_key: SecretStr | None = Field(None, alias="TOGETHER_API_KEY")

    search_api_provider: str = Field("tavily", alias="SEARCH_API_PROVIDER")
    search_api_key: SecretStr | None = Field(None, alias="SEARCH_API_KEY")

    # --- Cost controls — Mission Order §6: enforced in code, not just config ---
    hard_spend_cap_usd: Decimal = Field(..., alias="PILOT100_HARD_SPEND_CAP_USD")
    warn_spend_cap_usd: Decimal = Field(..., alias="PILOT100_WARN_SPEND_CAP_USD")

    storage_root: Path = Field(Path("./data"), alias="PILOT100_STORAGE_ROOT")
    run_name: str = Field(..., alias="PILOT100_RUN_NAME")

    @field_validator("warn_spend_cap_usd")
    @classmethod
    def warn_below_hard(cls, v: Decimal, info) -> Decimal:
        hard = info.data.get("hard_spend_cap_usd")
        if hard is not None and v > hard:
            raise ValueError("PILOT100_WARN_SPEND_CAP_USD must be <= PILOT100_HARD_SPEND_CAP_USD")
        return v

    @field_validator("hard_spend_cap_usd")
    @classmethod
    def hard_cap_positive(cls, v: Decimal) -> Decimal:
        if v <= 0:
            raise ValueError(
                "PILOT100_HARD_SPEND_CAP_USD must be set and positive — "
                "no run may proceed without a hard cap in place (Mission Order §6)."
            )
        return v


def load_settings() -> Settings:
    """Fail loudly at startup rather than later mid-run on a missing var."""
    return Settings()  # type: ignore[call-arg]  # values come from the environment
