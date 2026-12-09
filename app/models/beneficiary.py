import uuid
from datetime import datetime

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    String,
    Uuid,
    func,
    text,
    true,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.domain.beneficiaries import BANK_CODE_PATTERN, mask_account_number
from app.domain.wallets import CURRENCY_VALUES, Currency


def _sql_string_list(values: tuple[str, ...]) -> str:
    return ", ".join(f"'{value}'" for value in values)


class Beneficiary(Base):
    __tablename__ = "beneficiaries"
    __table_args__ = (
        CheckConstraint("btrim(name) <> ''", name="name_not_empty"),
        CheckConstraint("btrim(bank_name) <> ''", name="bank_name_not_empty"),
        CheckConstraint(
            f"bank_code ~ '{BANK_CODE_PATTERN}'",
            name="bank_code_valid",
        ),
        CheckConstraint(
            "account_number ~ '^[0-9]{10}$'",
            name="account_number_valid",
        ),
        CheckConstraint(
            f"currency IN ({_sql_string_list(CURRENCY_VALUES)})",
            name="currency_supported",
        ),
        Index(
            "ix_beneficiaries_user_id_is_active",
            "user_id",
            "is_active",
        ),
        Index(
            "uq_beneficiaries_active_user_bank_account",
            "user_id",
            "bank_code",
            "account_number",
            unique=True,
            postgresql_where=text("is_active"),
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
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    bank_name: Mapped[str] = mapped_column(String(255), nullable=False)
    bank_code: Mapped[str] = mapped_column(String(32), nullable=False)
    account_number: Mapped[str] = mapped_column(String(10), nullable=False)
    currency: Mapped[str] = mapped_column(
        String(3),
        nullable=False,
        default=Currency.NGN.value,
        server_default=Currency.NGN.value,
    )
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

    @property
    def account_number_masked(self) -> str:
        return mask_account_number(self.account_number)
