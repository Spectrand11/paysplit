import uuid
from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field

from app.domain.salary import (
    SplitAllocationStatus,
    SplitExecutionStatus,
    SplitExecutionTrigger,
)


class SplitAllocationResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    rule_id: uuid.UUID
    destination_type: str
    wallet_id: uuid.UUID | None
    beneficiary_id: uuid.UUID | None
    rule_priority: int
    rule_allocation_type: str
    rule_fixed_amount: int | None
    rule_percentage: Decimal | None
    destination_name: str
    destination_bank_name: str | None
    destination_bank_code: str | None
    destination_account_number_masked: str | None
    proposed_amount: int
    actual_amount: int
    status: SplitAllocationStatus
    failure_reason: str | None
    created_at: datetime
    updated_at: datetime


class SplitExecutionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    user_id: uuid.UUID
    salary_payment_id: uuid.UUID
    salary_account_id: uuid.UUID
    trigger_type: SplitExecutionTrigger
    status: SplitExecutionStatus
    idempotency_key: str | None
    currency: str
    proposed_total: int
    allocated_total: int
    remainder_amount: int
    failure_reason: str | None
    created_at: datetime
    completed_at: datetime | None
    updated_at: datetime
    allocations: list[SplitAllocationResponse] = Field(default_factory=list)


class SplitPreviewAllocationResponse(BaseModel):
    rule_id: uuid.UUID
    destination_type: str
    wallet_id: uuid.UUID | None
    beneficiary_id: uuid.UUID | None
    rule_priority: int
    rule_allocation_type: str
    rule_fixed_amount: int | None
    rule_percentage: Decimal | None
    destination_name: str
    proposed_amount: int
    planned_amount: int
    skip_reason: str | None


class SplitExecutionPreviewResponse(BaseModel):
    salary_payment_id: uuid.UUID
    currency: str
    available_amount: int
    proposed_total: int
    planned_total: int
    remainder_amount: int
    allocations: list[SplitPreviewAllocationResponse]


class ManualSplitExecutionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    idempotency_key: str = Field(min_length=1, max_length=128)


class ReconciliationResponse(BaseModel):
    checked: int
    succeeded: int
    failed: int
    uncertain: int
