from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    database_url: str = "sqlite:///./app.db"
    llm_api_key: str = ""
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
