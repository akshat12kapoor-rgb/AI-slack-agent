from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    ollama_host: str = "http://localhost:11434"
    ollama_model: str = "qwen2.5:7b"
    database_url: str = "postgresql+psycopg://jarvis:jarvis@localhost:5432/jarvis"
    log_level: str = "INFO"


@lru_cache
def get_settings() -> Settings:
    return Settings()
