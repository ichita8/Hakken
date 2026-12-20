from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    app_name: str = "Hakken"
    app_env: str = "development"
    host: str = "127.0.0.1"
    port: int = 8080
    secret_key: str = "development-only-change-me"
    database_url: str = "sqlite:///./hakken.db"
    api_key: str | None = None
    ai_api_key: str | None = None
    ai_base_url: str = "https://api.openai.com/v1"
    ai_model: str = "gpt-4o-mini"
    ai_timeout_seconds: float = 30.0
    ebay_client_id: str | None = None
    ebay_client_secret: str | None = None

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
