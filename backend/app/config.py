"""Application configuration (12-factor, environment driven)."""

from functools import lru_cache
from typing import Literal

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    # --- Application -------------------------------------------------------
    app_name: str = "FundLens API"
    app_version: str = "1.0.0"
    environment: Literal["development", "test", "production"] = "development"
    debug: bool = False
    log_level: str = "INFO"
    api_prefix: str = "/api"
    enable_docs: bool = True

    # --- Security ----------------------------------------------------------
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"
    admin_api_key: str = ""
    max_upload_bytes: int = 10 * 1024 * 1024
    ai_rate_limit_per_minute: int = 10

    # --- Database ----------------------------------------------------------
    database_url: str = "postgresql+psycopg://localhost:5433/fundlens"
    db_pool_size: int = 5
    db_max_overflow: int = 5
    db_pool_recycle_seconds: int = 1800
    db_echo: bool = False

    # --- Supabase Auth -----------------------------------------------------
    supabase_url: str = ""
    supabase_jwt_secret: str = ""
    supabase_jwt_audience: str = "authenticated"

    # --- AI providers (no model names are hardcoded in source; set via env) -
    ai_provider: Literal["groq", "openai"] = "groq"
    groq_api_key: str = ""
    groq_model: str = ""
    groq_base_url: str = "https://api.groq.com/openai/v1"
    openai_api_key: str = ""
    openai_model: str = ""
    openai_base_url: str = "https://api.openai.com/v1"
    openai_embedding_model: str = "text-embedding-3-small"
    openai_embedding_dimensions: int = 1536
    ai_timeout_seconds: float = 30.0
    ai_max_tokens: int = 900
    ai_temperature: float = 0.2

    # --- RAG ---------------------------------------------------------------
    rag_top_k: int = 4
    rag_min_similarity: float = 0.25
    rag_max_context_chars: int = 6000
    rag_chunk_size: int = 1000
    rag_chunk_overlap: int = 150

    # --- Financial analytics assumptions -----------------------------------
    risk_free_rate_annual: float = 0.065
    trading_days_per_year: int = 252
    metrics_cache_ttl_hours: int = 24

    # --- Data pipeline -----------------------------------------------------
    amfi_nav_all_url: str = "https://portal.amfiindia.com/spages/NAVAll.txt"
    amfi_history_url: str = "https://portal.amfiindia.com/DownloadNAVHistoryReport_Po.aspx"
    amfi_history_max_days: int = 90
    amfi_request_timeout_seconds: float = 120.0
    amfi_request_delay_seconds: float = 0.5
    history_lookback_years: int = 5

    @field_validator("environment", mode="before")
    @classmethod
    def _normalize_env(cls, v: str) -> str:
        return str(v).strip().lower()

    @field_validator("ai_provider", mode="before")
    @classmethod
    def _normalize_provider(cls, v: str) -> str:
        return str(v).strip().lower()

    @property
    def cors_origins_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @property
    def is_production(self) -> bool:
        return self.environment == "production"

    @property
    def auth_jwt_secret(self) -> str:
        """Symmetric secret for HS256 tokens (legacy Supabase projects / tests)."""
        return self.supabase_jwt_secret


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
