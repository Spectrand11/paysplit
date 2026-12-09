import uuid
from datetime import datetime

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    field_validator,
    model_validator,
)

from app.domain.beneficiaries import normalize_bank_code
from app.domain.wallets import Currency

ACCOUNT_NUMBER_PATTERN = r"^[0-9]{10}$"


class BeneficiaryCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=255)
    bank_name: str = Field(min_length=1, max_length=255)
    bank_code: str = Field(min_length=1, max_length=32)
    account_number: str = Field(pattern=ACCOUNT_NUMBER_PATTERN)
    currency: Currency = Currency.NGN

    @field_validator("name", "bank_name")
    @classmethod
    def validate_required_text(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Field must not be empty")
        return value

    @field_validator("bank_code")
    @classmethod
    def validate_bank_code(cls, value: str) -> str:
        return normalize_bank_code(value)


class BeneficiaryUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str | None = Field(default=None, min_length=1, max_length=255)
    bank_name: str | None = Field(default=None, min_length=1, max_length=255)
    bank_code: str | None = Field(default=None, min_length=1, max_length=32)
    account_number: str | None = Field(
        default=None,
        pattern=ACCOUNT_NUMBER_PATTERN,
    )
    currency: Currency | None = None

    @field_validator("name", "bank_name")
    @classmethod
    def validate_required_text(cls, value: str | None) -> str | None:
        if value is None:
            return None

        value = value.strip()
        if not value:
            raise ValueError("Field must not be empty")
        return value

    @field_validator("bank_code")
    @classmethod
    def validate_bank_code(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return normalize_bank_code(value)

    @model_validator(mode="after")
    def reject_null_fields(self) -> "BeneficiaryUpdate":
        for field in (
            "name",
            "bank_name",
            "bank_code",
            "account_number",
            "currency",
        ):
            if field in self.model_fields_set and getattr(self, field) is None:
                raise ValueError(f"{field} must not be null")
        return self


class BeneficiaryResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    user_id: uuid.UUID
    name: str
    bank_name: str
    bank_code: str
    account_number_masked: str
    currency: Currency
    is_active: bool
    created_at: datetime
    updated_at: datetime
