"""Runtime configuration.

`TRIAGE_MODE=auto` (the code default) uses the offline rules engine when
`OPENAI_API_KEY` is empty, and an OpenAI-compatible chat model when a key
is present. Set `TRIAGE_MODE=offline` to force the deterministic engine.
"""

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    triage_mode: str = "auto"
    openai_api_key: str = ""
    openai_base_url: str = "https://api.openai.com/v1"
    openai_model: str = "gpt-4o-mini"
    openai_timeout_seconds: float = 20.0
    llm_fallback_to_offline: bool = True

    database_path: str = "data/triage.db"
    confidence_threshold: float = 0.80

    webhook_url: str = ""
    webhook_max_attempts: int = 3
    webhook_backoff_base_seconds: float = 0.5
    webhook_timeout_seconds: float = 5.0

    seed_on_startup: bool = True

    @property
    def resolved_triage_mode(self) -> str:
        value = (self.triage_mode or "").strip().lower()
        if value in {"", "auto"}:
            return "llm" if self.openai_api_key.strip() else "offline"
        if value not in {"offline", "llm"}:
            raise ValueError("TRIAGE_MODE must be auto, offline, or llm")
        return value
