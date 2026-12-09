import uuid
from datetime import datetime

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    event,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.domain.salary import (
    LEDGER_ACCOUNT_TYPE_VALUES,
    LEDGER_DIRECTION_VALUES,
    NORMAL_BALANCE_VALUES,
)
from app.domain.wallets import CURRENCY_VALUES


def _sql_string_list(values: tuple[str, ...]) -> str:
    return ", ".join(f"'{value}'" for value in values)


class LedgerAccount(Base):
    __tablename__ = "ledger_accounts"
    __table_args__ = (
        UniqueConstraint("code", name="uq_ledger_accounts_code"),
        CheckConstraint(
            f"account_type IN ({_sql_string_list(LEDGER_ACCOUNT_TYPE_VALUES)})",
            name="account_type_valid",
        ),
        CheckConstraint(
            f"normal_balance IN ({_sql_string_list(NORMAL_BALANCE_VALUES)})",
            name="normal_balance_valid",
        ),
        CheckConstraint(
            f"currency IN ({_sql_string_list(CURRENCY_VALUES)})",
            name="currency_supported",
        ),
        CheckConstraint("btrim(code) <> ''", name="code_not_empty"),
        CheckConstraint("btrim(name) <> ''", name="name_not_empty"),
        Index(
            "ix_ledger_accounts_owner",
            "owner_type",
            "owner_id",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )
    code: Mapped[str] = mapped_column(String(255), nullable=False)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    account_type: Mapped[str] = mapped_column(String(16), nullable=False)
    normal_balance: Mapped[str] = mapped_column(String(6), nullable=False)
    owner_type: Mapped[str] = mapped_column(String(32), nullable=False)
    owner_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        nullable=True,
    )
    currency: Mapped[str] = mapped_column(String(3), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )


class Journal(Base):
    __tablename__ = "journals"
    __table_args__ = (
        UniqueConstraint(
            "idempotency_key",
            name="uq_journals_idempotency_key",
        ),
        CheckConstraint(
            "total_debit = total_credit",
            name="balanced",
        ),
        CheckConstraint(
            "total_debit > 0 AND total_credit > 0",
            name="totals_positive",
        ),
        CheckConstraint(
            f"currency IN ({_sql_string_list(CURRENCY_VALUES)})",
            name="currency_supported",
        ),
        Index(
            "ix_journals_reference",
            "reference_type",
            "reference_id",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )
    description: Mapped[str] = mapped_column(Text, nullable=False)
    reference_type: Mapped[str] = mapped_column(String(64), nullable=False)
    reference_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        nullable=True,
    )
    idempotency_key: Mapped[str | None] = mapped_column(
        String(255),
        nullable=True,
    )
    total_debit: Mapped[int] = mapped_column(BigInteger, nullable=False)
    total_credit: Mapped[int] = mapped_column(BigInteger, nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False)
    posted_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )


class LedgerEntry(Base):
    __tablename__ = "ledger_entries"
    __table_args__ = (
        CheckConstraint("amount > 0", name="amount_positive"),
        CheckConstraint(
            f"direction IN ({_sql_string_list(LEDGER_DIRECTION_VALUES)})",
            name="direction_valid",
        ),
        CheckConstraint(
            f"currency IN ({_sql_string_list(CURRENCY_VALUES)})",
            name="currency_supported",
        ),
        Index(
            "ix_ledger_entries_journal_id",
            "journal_id",
        ),
        Index(
            "ix_ledger_entries_account_id",
            "ledger_account_id",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )
    journal_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("journals.id", ondelete="RESTRICT"),
        nullable=False,
    )
    ledger_account_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("ledger_accounts.id", ondelete="RESTRICT"),
        nullable=False,
    )
    direction: Mapped[str] = mapped_column(String(6), nullable=False)
    amount: Mapped[int] = mapped_column(BigInteger, nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )


def _reject_financial_history_mutation(*args, **kwargs) -> None:
    raise ValueError("Posted financial history is immutable")


event.listen(
    Journal,
    "before_update",
    _reject_financial_history_mutation,
)
event.listen(
    Journal,
    "before_delete",
    _reject_financial_history_mutation,
)
event.listen(
    LedgerEntry,
    "before_update",
    _reject_financial_history_mutation,
)
event.listen(
    LedgerEntry,
    "before_delete",
    _reject_financial_history_mutation,
)
