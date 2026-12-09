import uuid

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.domain.salary import SalaryAccountStatus
from app.domain.wallets import Currency
from app.models.salary_account import SalaryAccount
from app.models.user import User
from app.providers.errors import ProviderError
from app.providers.salary_accounts import (
    SalaryAccountProvider,
    SalaryAccountProvisionRequest,
)
from app.services.audit import record_audit


class SalaryAccountNotFoundError(Exception):
    pass


class SalaryAccountConflictError(Exception):
    pass


class SalaryAccountProvisioningError(Exception):
    pass


def _placeholder_account_number() -> str:
    return f"T{uuid.uuid4().hex[:31]}"


def _placeholder_provider_reference() -> str:
    return f"pending:{uuid.uuid4().hex}"


def get_salary_account(
    db: Session,
    user_id: uuid.UUID,
) -> SalaryAccount:
    salary_account = db.scalar(
        select(SalaryAccount).where(SalaryAccount.user_id == user_id)
    )
    if salary_account is None:
        raise SalaryAccountNotFoundError
    return salary_account


def provision_salary_account(
    db: Session,
    user: User,
    provider: SalaryAccountProvider,
    currency: str = Currency.NGN.value,
) -> tuple[SalaryAccount, bool]:
    existing = db.scalar(
        select(SalaryAccount).where(SalaryAccount.user_id == user.id)
    )
    if existing is not None:
        return existing, False

    salary_account = SalaryAccount(
        user_id=user.id,
        provider=provider.provider_name,
        provider_reference=_placeholder_provider_reference(),
        account_number=_placeholder_account_number(),
        account_name=user.full_name,
        bank_name="pending provider registration",
        currency=currency,
        status=SalaryAccountStatus.PENDING.value,
    )

    try:
        with db.begin_nested():
            db.add(salary_account)
            db.flush()
    except IntegrityError as exc:
        existing = db.scalar(
            select(SalaryAccount).where(SalaryAccount.user_id == user.id)
        )
        if existing is not None:
            return existing, False
        raise SalaryAccountConflictError from exc

    try:
        provisioned = provider.provision_account(
            SalaryAccountProvisionRequest(
                user_id=user.id,
                user_email=user.email,
                account_name=user.full_name,
                currency=currency,
            )
        )
    except ProviderError as exc:
        db.rollback()
        raise SalaryAccountProvisioningError from exc

    salary_account.provider = provisioned.provider
    salary_account.provider_reference = provisioned.provider_reference
    salary_account.account_number = provisioned.account_number
    salary_account.account_name = provisioned.account_name
    salary_account.bank_name = provisioned.bank_name
    salary_account.bank_code = provisioned.bank_code
    salary_account.status = SalaryAccountStatus.ACTIVE.value

    record_audit(
        db,
        user_id=user.id,
        action="salary_account.provisioned",
        entity_type="salary_account",
        entity_id=salary_account.id,
        details={"provider": salary_account.provider},
    )

    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        existing = db.scalar(
            select(SalaryAccount).where(SalaryAccount.user_id == user.id)
        )
        if existing is not None:
            return existing, False

        sqlstate = getattr(exc.orig, "sqlstate", None)
        if sqlstate is None:
            sqlstate = getattr(exc.orig, "pgcode", None)
        if sqlstate == "23505":
            raise SalaryAccountConflictError from exc
        raise

    db.refresh(salary_account)
    return salary_account, True
