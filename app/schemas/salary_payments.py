import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.domain.salary import (
    EXPECTED_SALARY_DAY_MAX,
    EXPECTED_SALARY_DAY_MIN,
    SalaryPaymentStatus,
)
from app.domain.wallets import Currency
from app.schemas.split_executions import SplitExecutionResponse


class SalaryPaymentCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    provider: str = Field(min_length=1, max_length=32)
    provider_transaction_reference: str = Field(
        min_length=1,
        max_length=255,
    )
    provider_event_id: str = Field(min_length=1, max_length=255)
    amount: int = Field(gt=0)
    currency: Currency = Currency.NGN
    expected_salary_day: int | None = Field(
        default=None,
        ge=EXPECTED_SALARY_DAY_MIN,
        le=EXPECTED_SALARY_DAY_MAX,
    )

    @field_validator(
        "provider",
        "provider_transaction_reference",
        "provider_event_id",
    )
    @classmethod
    def validate_required_text(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Field must not be empty")
        return value


class SalaryPaymentProviderEvent(SalaryPaymentCreate):
    salary_account_number: str = Field(min_length=1, max_length=32)

    @field_validator("salary_account_number")
    @classmethod
    def validate_salary_account_number(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Salary account number must not be empty")
        return value


class SalaryPaymentResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    user_id: uuid.UUID
    salary_account_id: uuid.UUID
    provider: str
    provider_transaction_reference: str
    provider_event_id: str
    amount: int
    currency: Currency
    expected_salary_day: int | None
    status: SalaryPaymentStatus
    confirmed_at: datetime | None
    created_at: datetime
    updated_at: datetime


class SalaryPaymentConfirmationResponse(BaseModel):
    payment: SalaryPaymentResponse
    execution: SplitExecutionResponse | None
