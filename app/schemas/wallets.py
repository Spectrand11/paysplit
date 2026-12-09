import uuid
from datetime import datetime

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    field_validator,
    model_validator,
)

from app.domain.wallets import Currency, WalletCategory


class WalletCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=255)
    category: WalletCategory
    target_amount: int | None = Field(default=None, ge=0)
    currency: Currency = Currency.NGN

    @field_validator("name")
    @classmethod
    def validate_name(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Wallet name must not be empty")
        return value


class WalletUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str | None = Field(default=None, min_length=1, max_length=255)
    category: WalletCategory | None = None
    target_amount: int | None = Field(default=None, ge=0)
    currency: Currency | None = None

    @field_validator("name")
    @classmethod
    def validate_name(cls, value: str | None) -> str | None:
        if value is None:
            return None

        value = value.strip()
        if not value:
            raise ValueError("Wallet name must not be empty")
        return value

    @model_validator(mode="after")
    def reject_null_required_fields(self) -> "WalletUpdate":
        for field in ("name", "category", "currency"):
            if field in self.model_fields_set and getattr(self, field) is None:
                raise ValueError(f"{field} must not be null")
        return self


class WalletResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    user_id: uuid.UUID
    name: str
    category: WalletCategory
    target_amount: int | None
    currency: Currency
    balance: int = 0
    is_active: bool
    created_at: datetime
    updated_at: datetime
