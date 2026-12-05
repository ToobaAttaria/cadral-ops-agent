from decimal import Decimal
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    database_url: str = "sqlite:///./app.db"
    llm_api_key: str = ""
    groq_api_key: str = ""
    gemini_api_key: str = ""
    llm_provider: str = "groq"
    llm_model: str = ""
    llm_timeout_seconds: float = 15.0
    llm_fallback_provider: Literal["", "gemini"] = "gemini"
    llm_min_request_interval_seconds: float = Field(default=1.0, ge=0)
    router_mode: Literal["api", "finetuned"] = "api"
    refund_limit_gbp: Decimal = Decimal("100.00")
    rag_min_score: float = -7.0
    chroma_path: str = "./chroma_db"
    embedding_model: str = "BAAI/bge-small-en-v1.5"
    email_address: str = ""
    email_app_password: str = ""
    email_poll_interval_seconds: int = 60
    report_recipient: str = ""
    report_hour_utc: int = 8
    groq_input_price_per_million_usd: Decimal = Decimal("0")
    groq_output_price_per_million_usd: Decimal = Decimal("0")
    gemini_input_price_per_million_usd: Decimal = Decimal("0")
    gemini_output_price_per_million_usd: Decimal = Decimal("0")
    slack_webhook_url: str = ""
    outbox_max_attempts: int = 4
    outbox_base_delay_seconds: float = 1.0
    outbox_max_delay_seconds: float = 60.0
    outbox_worker_interval_seconds: int = 15
    jwt_secret: str = ""
    jwt_access_token_minutes: int = 30
    auth_cookie_secure: bool = False
    auth_cookie_samesite: Literal["lax", "strict", "none"] = "lax"
    cors_allowed_origins: str = "http://localhost:3000"
    admin_email: str = ""
    admin_password: str = ""
    agent_email: str = ""
    agent_password: str = ""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )


settings = Settings()
