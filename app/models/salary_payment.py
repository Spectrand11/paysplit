import uuid
from datetime import datetime

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    SmallInteger,
    String,
    UniqueConstraint,
    Uuid,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.domain.salary import (
    EXPECTED_SALARY_DAY_MAX,
    EXPECTED_SALARY_DAY_MIN,
    SALARY_PAYMENT_STATUS_VALUES,
    SalaryPaymentStatus,
)
from app.domain.wallets import CURRENCY_VALUES


def _sql_string_list(values: tuple[str, ...]) -> str:
    return ", ".join(f"'{value}'" for value in values)


class SalaryPayment(Base):
    __tablename__ = "salary_payments"
    __table_args__ = (
        UniqueConstraint(
            "provider",
            "provider_transaction_reference",
            name="uq_salary_payments_provider_transaction_reference",
        ),
        UniqueConstraint(
            "provider",
            "provider_event_id",
            name="uq_salary_payments_provider_event_id",
        ),
        CheckConstraint("amount > 0", name="amount_positive"),
        CheckConstraint(
            f"currency IN ({_sql_string_list(CURRENCY_VALUES)})",
            name="currency_supported",
        ),
        CheckConstraint(
            f"status IN ({_sql_string_list(SALARY_PAYMENT_STATUS_VALUES)})",
            name="status_valid",
        ),
        CheckConstraint(
            "expected_salary_day IS NULL OR "
            f"(expected_salary_day BETWEEN {EXPECTED_SALARY_DAY_MIN} "
            f"AND {EXPECTED_SALARY_DAY_MAX})",
            name="expected_salary_day_valid",
        ),
        Index(
            "ix_salary_payments_user_id_created_at",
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
    salary_account_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("salary_accounts.id", ondelete="RESTRICT"),
        nullable=False,
    )
    provider: Mapped[str] = mapped_column(String(32), nullable=False)
    provider_transaction_reference: Mapped[str] = mapped_column(
        String(255),
        nullable=False,
    )
    provider_event_id: Mapped[str] = mapped_column(
        String(255),
        nullable=False,
    )
    amount: Mapped[int] = mapped_column(BigInteger, nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False)
    expected_salary_day: Mapped[int | None] = mapped_column(
        SmallInteger,
        nullable=True,
    )
    status: Mapped[str] = mapped_column(
        String(16),
        nullable=False,
        default=SalaryPaymentStatus.PENDING.value,
        server_default=SalaryPaymentStatus.PENDING.value,
    )
    confirmed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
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
