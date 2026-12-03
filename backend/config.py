from decimal import Decimal
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    database_url: str = "sqlite:///./app.db"
    llm_api_key: str = ""
    groq_api_key: str = ""
    gemini_api_key: str = ""
    llm_provider: str = "groq"
    llm_model: str = ""
    llm_timeout_seconds: float = 30.0
    router_mode: Literal["api", "finetuned"] = "api"
    refund_limit_gbp: Decimal = Decimal("100.00")
    rag_min_score: float = 1.5
    chroma_path: str = "./chroma_db"
    embedding_model: str = "BAAI/bge-small-en-v1.5"
    email_address: str = ""
    email_app_password: str = ""
    email_poll_interval_seconds: int = 60
    jwt_secret: str = "change-me-in-development"
    admin_email: str = "admin@cadral.example"
    admin_password: str = "Admin123!"
    agent_email: str = "agent@cadral.example"
    agent_password: str = "Agent123!"

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )


settings = Settings()
