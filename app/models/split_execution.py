import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.domain.salary import (
    SPLIT_ALLOCATION_STATUS_VALUES,
    SPLIT_EXECUTION_STATUS_VALUES,
    SPLIT_EXECUTION_TRIGGER_VALUES,
)
from app.domain.wallets import CURRENCY_VALUES


def _sql_string_list(values: tuple[str, ...]) -> str:
    return ", ".join(f"'{value}'" for value in values)


class SplitExecution(Base):
    __tablename__ = "split_executions"
    __table_args__ = (
        UniqueConstraint(
            "user_id",
            "idempotency_key",
            name="uq_split_executions_user_idempotency_key",
        ),
        CheckConstraint(
            f"trigger_type IN ({_sql_string_list(SPLIT_EXECUTION_TRIGGER_VALUES)})",
            name="trigger_type_valid",
        ),
        CheckConstraint(
            f"status IN ({_sql_string_list(SPLIT_EXECUTION_STATUS_VALUES)})",
            name="status_valid",
        ),
        CheckConstraint(
            f"currency IN ({_sql_string_list(CURRENCY_VALUES)})",
            name="currency_supported",
        ),
        CheckConstraint(
            "proposed_total >= 0 AND allocated_total >= 0 "
            "AND remainder_amount >= 0",
            name="amounts_non_negative",
        ),
        Index(
            "uq_split_executions_automatic_payment",
            "salary_payment_id",
            unique=True,
            postgresql_where=text("trigger_type = 'automatic'"),
        ),
        Index(
            "ix_split_executions_user_id_created_at",
            "user_id",
            "created_at",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )
    salary_payment_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("salary_payments.id", ondelete="RESTRICT"),
        nullable=False,
    )
    salary_account_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("salary_accounts.id", ondelete="RESTRICT"),
        nullable=False,
    )
    trigger_type: Mapped[str] = mapped_column(String(16), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    idempotency_key: Mapped[str | None] = mapped_column(
        String(128),
        nullable=True,
    )
    currency: Mapped[str] = mapped_column(String(3), nullable=False)
    proposed_total: Mapped[int] = mapped_column(BigInteger, nullable=False)
    allocated_total: Mapped[int] = mapped_column(BigInteger, nullable=False)
    remainder_amount: Mapped[int] = mapped_column(BigInteger, nullable=False)
    failure_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )
    completed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )
    allocations: Mapped[list["SplitAllocation"]] = relationship(
        back_populates="execution",
        order_by="SplitAllocation.created_at",
    )


class SplitAllocation(Base):
    __tablename__ = "split_allocations"
    __table_args__ = (
        CheckConstraint(
            "destination_type IN ('wallet', 'beneficiary')",
            name="destination_type_valid",
        ),
        CheckConstraint(
            "(destination_type = 'wallet' AND wallet_id IS NOT NULL "
            "AND beneficiary_id IS NULL) OR "
            "(destination_type = 'beneficiary' AND beneficiary_id IS NOT NULL "
            "AND wallet_id IS NULL)",
            name="destination_consistent",
        ),
        CheckConstraint(
            f"status IN ({_sql_string_list(SPLIT_ALLOCATION_STATUS_VALUES)})",
            name="status_valid",
        ),
        CheckConstraint(
            "proposed_amount >= 0 AND actual_amount >= 0",
            name="amounts_non_negative",
        ),
        CheckConstraint(
            "actual_amount <= proposed_amount",
            name="actual_within_proposed",
        ),
        Index(
            "ix_split_allocations_execution_id",
            "execution_id",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )
    execution_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("split_executions.id", ondelete="RESTRICT"),
        nullable=False,
    )
    rule_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("split_rules.id", ondelete="RESTRICT"),
        nullable=False,
    )
    destination_type: Mapped[str] = mapped_column(String(16), nullable=False)
    wallet_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("wallets.id", ondelete="RESTRICT"),
        nullable=True,
    )
    beneficiary_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("beneficiaries.id", ondelete="RESTRICT"),
        nullable=True,
    )
    rule_priority: Mapped[int] = mapped_column(Integer, nullable=False)
    rule_allocation_type: Mapped[str] = mapped_column(
        String(16),
        nullable=False,
    )
    rule_fixed_amount: Mapped[int | None] = mapped_column(
        BigInteger,
        nullable=True,
    )
    rule_percentage: Mapped[Decimal | None] = mapped_column(
        Numeric(5, 2),
        nullable=True,
    )
    destination_name: Mapped[str] = mapped_column(String(255), nullable=False)
    destination_bank_name: Mapped[str | None] = mapped_column(
        String(255),
        nullable=True,
    )
    destination_bank_code: Mapped[str | None] = mapped_column(
        String(32),
        nullable=True,
    )
    destination_account_number_masked: Mapped[str | None] = mapped_column(
        String(10),
        nullable=True,
    )
    destination_account_number_snapshot: Mapped[str | None] = mapped_column(
        String(10),
        nullable=True,
    )
    proposed_amount: Mapped[int] = mapped_column(BigInteger, nullable=False)
    actual_amount: Mapped[int] = mapped_column(BigInteger, nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    failure_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )
    execution: Mapped[SplitExecution] = relationship(
        back_populates="allocations"
    )
