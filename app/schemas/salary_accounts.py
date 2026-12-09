import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict

from app.domain.salary import SalaryAccountStatus
from app.domain.wallets import Currency


class SalaryAccountCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    currency: Currency = Currency.NGN


class SalaryAccountResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    user_id: uuid.UUID
    provider: str
    provider_reference: str
    account_number: str
    account_name: str
    bank_name: str
    bank_code: str | None
    currency: Currency
    status: SalaryAccountStatus
    created_at: datetime
    updated_at: datetime
