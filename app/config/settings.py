from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    ollama_host: str = "http://localhost:11434"
    ollama_model: str = "qwen2.5:7b"
    database_url: str = "postgresql+psycopg://jarvis:jarvis@localhost:5432/jarvis"
    log_level: str = "INFO"
    user_timezone: str = "UTC"

    accounts_config_path: str = "config/accounts.json"
    default_account: str = "personal"

    calendar_provider: str = "mock"
    google_credentials_path: str = "secrets/credentials.json"
    google_token_path: str = "secrets/token.json"

    slack_bot_token: str = ""
    slack_app_token: str = ""


@lru_cache
def get_settings() -> Settings:
    return Settings()
