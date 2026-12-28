from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parents[1]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=BACKEND_DIR / ".env", extra="ignore")

    environment: str = "development"
    database_url: str = "postgresql+psycopg://influencer:change-me@127.0.0.1:5544/influencer"
    test_database_url: str = ""
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"

    secret_key: str = "change-me"
    pii_encryption_key: str = "change-me"
    access_token_minutes: int = 480
    seed_password: str = ""

    ai_mode: str = "auto"
    anthropic_api_key: str = ""
    anthropic_model: str = "claude-opus-5-6"
    llm_effort: str = "medium"
    llm_max_tokens: int = 8000
    llm_timeout_seconds: float = 120

    workflow_workers: int = 4
    agent_concurrency: int = 8
    batch_size: int = 10
    max_retries: int = 4
    retry_base_seconds: float = 1.0
    provider_timeout_seconds: float = 20
    provider_rate_per_minute: int = 120
    profile_cache_hours: int = 24
    max_upload_mb: int = 10
    max_upload_rows: int = 10000

    data_providers: str = "csv,mock"
    meta_graph_version: str = "v27.0"
    meta_access_token: str = ""
    meta_ig_user_id: str = ""
    third_party_name: str = ""
    third_party_base_url: str = ""
    third_party_api_key: str = ""
    third_party_mapping_file: str = ""

    outreach_providers: str = "simulated"
    meta_messaging_token: str = ""
    meta_messaging_ig_id: str = ""
    meta_app_secret: str = ""
    meta_webhook_verify_token: str = ""
    follow_up_days: int = 4

    retention_days: int = 365

    @property
    def cors_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @property
    def data_provider_list(self) -> list[str]:
        return [p.strip() for p in self.data_providers.split(",") if p.strip()]

    @property
    def outreach_provider_list(self) -> list[str]:
        return [p.strip() for p in self.outreach_providers.split(",") if p.strip()]

    @property
    def use_claude(self) -> bool:
        if self.ai_mode == "rules":
            return False
        return bool(self.anthropic_api_key) or self.ai_mode == "claude"

    def check(self) -> None:
        """Refuse to start with placeholder secrets."""
        problems = []
        for name in ("secret_key", "pii_encryption_key"):
            if getattr(self, name) in ("", "change-me"):
                problems.append(f"{name.upper()} is not set")
        if self.ai_mode == "claude" and not self.anthropic_api_key:
            problems.append("AI_MODE=claude needs ANTHROPIC_API_KEY")
        if problems:
            raise RuntimeError("Configuration error: " + "; ".join(problems) + ". See backend/.env.example")


@lru_cache
def get_settings() -> Settings:
    return Settings()
