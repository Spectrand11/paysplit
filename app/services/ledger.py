import uuid
from collections.abc import Iterable, Sequence
from dataclasses import dataclass

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.domain.salary import (
    LedgerAccountType,
    LedgerDirection,
    NormalBalance,
    SYSTEM_SALARY_RECEIPTS_CODE,
)
from app.models.beneficiary import Beneficiary
from app.models.ledger import Journal, LedgerAccount, LedgerEntry
from app.models.salary_account import SalaryAccount
from app.models.wallet import Wallet


class LedgerError(Exception):
    pass


@dataclass(frozen=True)
class PostingLine:
    account: LedgerAccount
    direction: LedgerDirection
    amount: int


def salary_account_code(salary_account_id: uuid.UUID, currency: str) -> str:
    return f"salary:{salary_account_id}:{currency}"


def wallet_account_code(wallet_id: uuid.UUID, currency: str) -> str:
    return f"wallet:{wallet_id}:{currency}"


def beneficiary_clearing_code(
    beneficiary_id: uuid.UUID,
    currency: str,
) -> str:
    return f"beneficiary:{beneficiary_id}:{currency}"


def get_or_create_account(
    db: Session,
    *,
    code: str,
    name: str,
    account_type: LedgerAccountType,
    normal_balance: NormalBalance,
    owner_type: str,
    owner_id: uuid.UUID | None,
    currency: str,
) -> LedgerAccount:
    account = db.scalar(
        select(LedgerAccount)
        .where(LedgerAccount.code == code)
        .with_for_update()
    )
    if account is not None:
        return account

    account = LedgerAccount(
        code=code,
        name=name,
        account_type=account_type.value,
        normal_balance=normal_balance.value,
        owner_type=owner_type,
        owner_id=owner_id,
        currency=currency,
    )
    try:
        with db.begin_nested():
            db.add(account)
            db.flush()
    except IntegrityError:
        account = db.scalar(
            select(LedgerAccount)
            .where(LedgerAccount.code == code)
            .with_for_update()
        )
        if account is None:
            raise
    return account


def system_salary_receipts_account(
    db: Session,
    currency: str,
) -> LedgerAccount:
    return get_or_create_account(
        db,
        code=f"{SYSTEM_SALARY_RECEIPTS_CODE}:{currency}",
        name="Salary receipts from external provider",
        account_type=LedgerAccountType.ASSET,
        normal_balance=NormalBalance.DEBIT,
        owner_type="system",
        owner_id=None,
        currency=currency,
    )


def salary_account_ledger_account(
    db: Session,
    salary_account: SalaryAccount,
) -> LedgerAccount:
    return get_or_create_account(
        db,
        code=salary_account_code(salary_account.id, salary_account.currency),
        name=f"Salary account {salary_account.account_number}",
        account_type=LedgerAccountType.LIABILITY,
        normal_balance=NormalBalance.CREDIT,
        owner_type="salary_account",
        owner_id=salary_account.id,
        currency=salary_account.currency,
    )


def wallet_ledger_account(
    db: Session,
    wallet: Wallet,
) -> LedgerAccount:
    return get_or_create_account(
        db,
        code=wallet_account_code(wallet.id, wallet.currency),
        name=f"Wallet {wallet.name}",
        account_type=LedgerAccountType.LIABILITY,
        normal_balance=NormalBalance.CREDIT,
        owner_type="wallet",
        owner_id=wallet.id,
        currency=wallet.currency,
    )


def beneficiary_clearing_account(
    db: Session,
    beneficiary: Beneficiary,
) -> LedgerAccount:
    return get_or_create_account(
        db,
        code=beneficiary_clearing_code(
            beneficiary.id,
            beneficiary.currency,
        ),
        name=f"Beneficiary clearing {beneficiary.name}",
        account_type=LedgerAccountType.LIABILITY,
        normal_balance=NormalBalance.CREDIT,
        owner_type="beneficiary",
        owner_id=beneficiary.id,
        currency=beneficiary.currency,
    )


def post_journal(
    db: Session,
    *,
    description: str,
    reference_type: str,
    reference_id: uuid.UUID | None,
    currency: str,
    lines: Sequence[PostingLine],
    idempotency_key: str | None = None,
) -> Journal:
    if not lines:
        raise LedgerError("A journal requires at least one posting line")

    if idempotency_key is not None:
        existing = db.scalar(
            select(Journal).where(
                Journal.idempotency_key == idempotency_key
            )
        )
        if existing is not None:
            return existing

    total_debit = sum(
        line.amount
        for line in lines
        if line.direction is LedgerDirection.DEBIT
    )
    total_credit = sum(
        line.amount
        for line in lines
        if line.direction is LedgerDirection.CREDIT
    )

    if total_debit != total_credit or total_debit <= 0:
        raise LedgerError("Journal postings must balance and be positive")

    for line in lines:
        if line.amount <= 0:
            raise LedgerError("Journal posting amounts must be positive")
        if line.account.currency != currency:
            raise LedgerError(
                "Journal posting currencies must match the journal currency"
            )

    journal = Journal(
        description=description,
        reference_type=reference_type,
        reference_id=reference_id,
        idempotency_key=idempotency_key,
        total_debit=total_debit,
        total_credit=total_credit,
        currency=currency,
    )
    db.add(journal)
    db.flush()

    for line in lines:
        db.add(
            LedgerEntry(
                journal_id=journal.id,
                ledger_account_id=line.account.id,
                direction=line.direction.value,
                amount=line.amount,
                currency=currency,
            )
        )
    db.flush()
    return journal


def account_balance(db: Session, account: LedgerAccount) -> int:
    totals = dict(
        db.execute(
            select(LedgerEntry.direction, func.sum(LedgerEntry.amount))
            .where(LedgerEntry.ledger_account_id == account.id)
            .group_by(LedgerEntry.direction)
        ).all()
    )
    total_debit = int(totals.get(LedgerDirection.DEBIT.value, 0) or 0)
    total_credit = int(totals.get(LedgerDirection.CREDIT.value, 0) or 0)

    if account.normal_balance == NormalBalance.DEBIT.value:
        return total_debit - total_credit
    return total_credit - total_debit


def salary_account_balance(
    db: Session,
    salary_account: SalaryAccount,
) -> int:
    account = salary_account_ledger_account(db, salary_account)
    return account_balance(db, account)


def _account_balance_by_code(
    db: Session,
    code: str,
) -> int:
    account = db.scalar(
        select(LedgerAccount).where(LedgerAccount.code == code)
    )
    if account is None:
        return 0
    return account_balance(db, account)


def wallet_balance(
    db: Session,
    wallet_id: uuid.UUID,
    currency: str,
) -> int:
    return _account_balance_by_code(
        db,
        wallet_account_code(wallet_id, currency),
    )


def wallet_balances(
    db: Session,
    wallets: Iterable[Wallet],
) -> dict[uuid.UUID, int]:
    wallet_list = list(wallets)
    if not wallet_list:
        return {}

    code_to_wallet = {
        wallet_account_code(wallet.id, wallet.currency): wallet.id
        for wallet in wallet_list
    }
    accounts = db.scalars(
        select(LedgerAccount).where(
            LedgerAccount.code.in_(code_to_wallet.keys())
        )
    ).all()
    accounts_by_code = {account.code: account for account in accounts}

    totals_by_account: dict[uuid.UUID, dict[str, int]] = {}
    if accounts:
        rows = db.execute(
            select(
                LedgerEntry.ledger_account_id,
                LedgerEntry.direction,
                func.sum(LedgerEntry.amount),
            )
            .where(
                LedgerEntry.ledger_account_id.in_(
                    account.id for account in accounts
                )
            )
            .group_by(LedgerEntry.ledger_account_id, LedgerEntry.direction)
        ).all()
        for account_id, direction, amount in rows:
            totals_by_account.setdefault(account_id, {})[direction] = int(
                amount or 0
            )

    balances = {wallet.id: 0 for wallet in wallet_list}
    for wallet in wallet_list:
        code = wallet_account_code(wallet.id, wallet.currency)
        account = accounts_by_code.get(code)
        if account is None:
            continue
        totals = totals_by_account.get(account.id, {})
        total_debit = totals.get(LedgerDirection.DEBIT.value, 0)
        total_credit = totals.get(LedgerDirection.CREDIT.value, 0)
        if account.normal_balance == NormalBalance.DEBIT.value:
            balances[wallet.id] = total_debit - total_credit
        else:
            balances[wallet.id] = total_credit - total_debit

    return balances
