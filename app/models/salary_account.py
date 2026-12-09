import uuid
from datetime import datetime

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    String,
    UniqueConstraint,
    Uuid,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.domain.salary import (
    SALARY_ACCOUNT_STATUS_VALUES,
    SalaryAccountStatus,
)
from app.domain.wallets import CURRENCY_VALUES, Currency


def _sql_string_list(values: tuple[str, ...]) -> str:
    return ", ".join(f"'{value}'" for value in values)


class SalaryAccount(Base):
    __tablename__ = "salary_accounts"
    __table_args__ = (
        UniqueConstraint("user_id", name="uq_salary_accounts_user_id"),
        UniqueConstraint(
            "provider",
            "provider_reference",
            name="uq_salary_accounts_provider_reference",
        ),
        UniqueConstraint(
            "provider",
            "account_number",
            name="uq_salary_accounts_provider_account_number",
        ),
        CheckConstraint(
            f"status IN ({_sql_string_list(SALARY_ACCOUNT_STATUS_VALUES)})",
            name="status_valid",
        ),
        CheckConstraint(
            f"currency IN ({_sql_string_list(CURRENCY_VALUES)})",
            name="currency_supported",
        ),
        CheckConstraint(
            "btrim(provider) <> ''",
            name="provider_not_empty",
        ),
        CheckConstraint(
            "btrim(account_number) <> ''",
            name="account_number_not_empty",
        ),
        CheckConstraint(
            "btrim(account_name) <> ''",
            name="account_name_not_empty",
        ),
        CheckConstraint(
            "btrim(bank_name) <> ''",
            name="bank_name_not_empty",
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
    provider: Mapped[str] = mapped_column(String(32), nullable=False)
    provider_reference: Mapped[str] = mapped_column(
        String(128),
        nullable=False,
    )
    account_number: Mapped[str] = mapped_column(String(32), nullable=False)
    account_name: Mapped[str] = mapped_column(String(255), nullable=False)
    bank_name: Mapped[str] = mapped_column(String(255), nullable=False)
    bank_code: Mapped[str | None] = mapped_column(String(32), nullable=True)
    currency: Mapped[str] = mapped_column(
        String(3),
        nullable=False,
        default=Currency.NGN.value,
        server_default=Currency.NGN.value,
    )
    status: Mapped[str] = mapped_column(
        String(16),
        nullable=False,
        default=SalaryAccountStatus.PENDING.value,
        server_default=SalaryAccountStatus.PENDING.value,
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
