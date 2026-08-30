from functools import lru_cache
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    app_name: str = "FraudShield Analytics"
    database_url: str = "sqlite:///./fraudshield.db"
    secret_key: str = "development-only-change-me"
    access_token_expire_minutes: int = 480
    risk_threshold: float = 0.70
    cors_origins: str = "http://localhost:8501"
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")


@lru_cache
def get_settings() -> Settings:
    return Settings()
