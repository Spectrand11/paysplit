from functools import lru_cache

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    app_name: str = "paysplit"
    app_version: str = "0.1.0"
    environment: str = "development"
    debug: bool = False
    log_level: str = "INFO"

    database_url: SecretStr = Field(..., min_length=1)
    db_echo: bool = False
    db_pool_pre_ping: bool = True

    jwt_secret_key: SecretStr = Field(..., min_length=32)
    access_token_expire_minutes: int = Field(default=30, ge=1)

    @property
    def sqlalchemy_database_url(self) -> str:
        value = self.database_url.get_secret_value().strip()

        if value.startswith("postgres://"):
            value = "postgresql+psycopg://" + value[len("postgres://") :]
        elif value.startswith("postgresql://"):
            value = "postgresql+psycopg://" + value[len("postgresql://") :]

        if not value:
            raise ValueError("DATABASE_URL must not be empty")

        return value


@lru_cache
def get_settings() -> Settings:
    return Settings()
