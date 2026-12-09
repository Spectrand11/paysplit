from functools import lru_cache

from pydantic import Field, SecretStr, model_validator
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
    email_verification_expire_minutes: int = Field(default=30, ge=1)
    password_reset_expire_minutes: int = Field(default=30, ge=1)
    email_from: str = "no-reply@paysplit.local"
    email_provider: str = "development"
    email_smtp_host: str | None = None
    email_smtp_port: int = Field(default=587, ge=1, le=65535)
    email_smtp_username: str | None = None
    email_smtp_password: SecretStr | None = None
    email_smtp_use_tls: bool = True

    salary_payment_simulation_enabled: bool = Field(
        default=False,
        description=(
            "Enables the synthetic salary-payment provider event endpoint. "
            "This is only for development and tests and is not real provider "
            "verification."
        ),
    )
    salary_payment_simulation_token: SecretStr | None = Field(
        default=None,
        description=(
            "Shared token required by the synthetic provider event endpoint. "
            "Only used when salary_payment_simulation_enabled is true."
        ),
    )

    @model_validator(mode="after")
    def validate_salary_payment_simulation(self) -> "Settings":
        if not self.salary_payment_simulation_enabled:
            return self

        if self.environment not in {"development", "test"}:
            raise ValueError(
                "Salary payment simulation is only allowed in development "
                "or test environments"
            )

        if self.salary_payment_simulation_token is None:
            raise ValueError(
                "SALARY_PAYMENT_SIMULATION_TOKEN is required when salary "
                "payment simulation is enabled"
            )

        if len(self.salary_payment_simulation_token.get_secret_value()) < 32:
            raise ValueError(
                "SALARY_PAYMENT_SIMULATION_TOKEN must be at least 32 characters"
            )

        return self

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
