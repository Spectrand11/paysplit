import uuid
from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.domain.split_rules import (
    PRIORITY_MAX,
    PRIORITY_MIN,
    SplitAllocationType,
)


class SplitRuleCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    wallet_id: uuid.UUID | None = None
    beneficiary_id: uuid.UUID | None = None
    allocation_type: SplitAllocationType
    fixed_amount: int | None = Field(default=None, gt=0)
    percentage: Decimal | None = Field(
        default=None,
        gt=0,
        le=100,
        max_digits=5,
        decimal_places=2,
    )
    priority: int = Field(ge=PRIORITY_MIN, le=PRIORITY_MAX)

    @model_validator(mode="after")
    def validate_destination(self) -> "SplitRuleCreate":
        if (self.wallet_id is None) == (self.beneficiary_id is None):
            raise ValueError("Exactly one destination must be specified")
        return self

    @model_validator(mode="after")
    def validate_allocation(self) -> "SplitRuleCreate":
        if self.allocation_type is SplitAllocationType.FIXED:
            if self.fixed_amount is None or self.percentage is not None:
                raise ValueError(
                    "Fixed rules require fixed_amount and no percentage"
                )
        elif self.percentage is None or self.fixed_amount is not None:
            raise ValueError(
                "Percentage rules require percentage and no fixed_amount"
            )
        return self


class SplitRuleUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    wallet_id: uuid.UUID | None = None
    beneficiary_id: uuid.UUID | None = None
    allocation_type: SplitAllocationType | None = None
    fixed_amount: int | None = Field(default=None, gt=0)
    percentage: Decimal | None = Field(
        default=None,
        gt=0,
        le=100,
        max_digits=5,
        decimal_places=2,
    )
    priority: int | None = Field(default=None, ge=PRIORITY_MIN, le=PRIORITY_MAX)

    @model_validator(mode="after")
    def validate_destination(self) -> "SplitRuleUpdate":
        if {"wallet_id", "beneficiary_id"} & self.model_fields_set:
            if (self.wallet_id is None) == (self.beneficiary_id is None):
                raise ValueError("Exactly one destination must be specified")
        return self

    @model_validator(mode="after")
    def reject_null_required_fields(self) -> "SplitRuleUpdate":
        for field in ("allocation_type", "priority"):
            if field in self.model_fields_set and getattr(self, field) is None:
                raise ValueError(f"{field} must not be null")
        return self

    @model_validator(mode="after")
    def validate_allocation_fields(self) -> "SplitRuleUpdate":
        if self.fixed_amount is not None and self.percentage is not None:
            raise ValueError("Specify only one allocation value")

        if (
            self.allocation_type is SplitAllocationType.FIXED
            and "percentage" in self.model_fields_set
            and self.percentage is not None
        ):
            raise ValueError("Fixed rules must not include percentage")

        if (
            self.allocation_type is SplitAllocationType.PERCENTAGE
            and "fixed_amount" in self.model_fields_set
            and self.fixed_amount is not None
        ):
            raise ValueError("Percentage rules must not include fixed_amount")

        return self


class SplitRuleResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    user_id: uuid.UUID
    wallet_id: uuid.UUID | None
    beneficiary_id: uuid.UUID | None
    allocation_type: SplitAllocationType
    fixed_amount: int | None
    percentage: Decimal | None
    priority: int
    is_active: bool
    created_at: datetime
    updated_at: datetime
