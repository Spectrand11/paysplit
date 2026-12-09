import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Uuid,
    func,
    text,
    true,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.domain.split_rules import (
    PRIORITY_MAX,
    PRIORITY_MIN,
    SPLIT_ALLOCATION_TYPE_VALUES,
)


def _sql_string_list(values: tuple[str, ...]) -> str:
    return ", ".join(f"'{value}'" for value in values)


class SplitRule(Base):
    __tablename__ = "split_rules"
    __table_args__ = (
        CheckConstraint(
            "num_nonnulls(wallet_id, beneficiary_id) = 1",
            name="exactly_one_destination",
        ),
        CheckConstraint(
            f"allocation_type IN ({_sql_string_list(SPLIT_ALLOCATION_TYPE_VALUES)})",
            name="allocation_type_valid",
        ),
        CheckConstraint(
            f"priority BETWEEN {PRIORITY_MIN} AND {PRIORITY_MAX}",
            name="priority_range",
        ),
        CheckConstraint(
            "(allocation_type = 'fixed' AND fixed_amount IS NOT NULL "
            "AND fixed_amount > 0 AND percentage IS NULL) OR "
            "(allocation_type = 'percentage' AND percentage IS NOT NULL "
            "AND percentage > 0 AND percentage <= 100 AND fixed_amount IS NULL)",
            name="allocation_values_valid",
        ),
        Index(
            "ix_split_rules_user_id_is_active",
            "user_id",
            "is_active",
        ),
        Index(
            "uq_split_rules_active_wallet",
            "wallet_id",
            unique=True,
            postgresql_where=text("is_active AND wallet_id IS NOT NULL"),
        ),
        Index(
            "uq_split_rules_active_beneficiary",
            "beneficiary_id",
            unique=True,
            postgresql_where=text(
                "is_active AND beneficiary_id IS NOT NULL"
            ),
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
    allocation_type: Mapped[str] = mapped_column(String(16), nullable=False)
    fixed_amount: Mapped[int | None] = mapped_column(
        BigInteger,
        nullable=True,
    )
    percentage: Mapped[Decimal | None] = mapped_column(
        Numeric(5, 2),
        nullable=True,
    )
    priority: Mapped[int] = mapped_column(Integer, nullable=False)
    is_active: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=True,
        server_default=true(),
    )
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
