import uuid
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.domain.salary import (
    LedgerDirection,
    SalaryAccountStatus,
    SalaryPaymentStatus,
)
from app.models.salary_account import SalaryAccount
from app.models.salary_payment import SalaryPayment
from app.providers.salary_payments import VerifiedSalaryPaymentEvent
from app.providers.transfers import BeneficiaryTransferProvider
from app.schemas.salary_payments import SalaryPaymentCreate
from app.services import ledger
from app.services.audit import record_audit


class SalaryPaymentNotFoundError(Exception):
    pass


class SalaryPaymentValidationError(Exception):
    pass


class DuplicateSalaryPaymentError(Exception):
    pass


class SalaryPaymentTransitionError(Exception):
    pass


class SalaryPaymentEventConflictError(Exception):
    pass


def _sqlstate(exc: IntegrityError) -> str | None:
    value = getattr(exc.orig, "sqlstate", None)
    if value is None:
        value = getattr(exc.orig, "pgcode", None)
    return value


def get_salary_account_for_user(
    db: Session,
    user_id: uuid.UUID,
) -> SalaryAccount:
    salary_account = db.scalar(
        select(SalaryAccount).where(SalaryAccount.user_id == user_id)
    )
    if salary_account is None:
        raise SalaryPaymentValidationError(
            "Provision a salary account before recording salary payments"
        )
    return salary_account


def create_salary_payment(
    db: Session,
    user_id: uuid.UUID,
    data: SalaryPaymentCreate,
) -> SalaryPayment:
    salary_account = get_salary_account_for_user(db, user_id)

    if salary_account.status != SalaryAccountStatus.ACTIVE.value:
        raise SalaryPaymentValidationError(
            "Salary account must be active before recording payments"
        )
    if data.currency.value != salary_account.currency:
        raise SalaryPaymentValidationError(
            "Salary payment currency must match the salary account currency"
        )
    if data.provider != salary_account.provider:
        raise SalaryPaymentValidationError(
            "Salary payment provider must match the salary account provider"
        )

    payment = SalaryPayment(
        user_id=user_id,
        salary_account_id=salary_account.id,
        provider=data.provider,
        provider_transaction_reference=data.provider_transaction_reference,
        provider_event_id=data.provider_event_id,
        amount=data.amount,
        currency=data.currency.value,
        expected_salary_day=data.expected_salary_day,
        status=SalaryPaymentStatus.PENDING.value,
    )
    db.add(payment)

    try:
        db.flush()
        record_audit(
            db,
            user_id=user_id,
            action="salary_payment.received",
            entity_type="salary_payment",
            entity_id=payment.id,
            details={"amount": payment.amount, "currency": payment.currency},
        )
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        if _sqlstate(exc) == "23505":
            raise DuplicateSalaryPaymentError from exc
        raise

    db.refresh(payment)
    return payment


def list_salary_payments(
    db: Session,
    user_id: uuid.UUID,
) -> list[SalaryPayment]:
    payments = db.scalars(
        select(SalaryPayment)
        .where(SalaryPayment.user_id == user_id)
        .order_by(SalaryPayment.created_at.desc())
    )
    return list(payments.all())


def get_salary_payment(
    db: Session,
    user_id: uuid.UUID,
    payment_id: uuid.UUID,
) -> SalaryPayment:
    payment = db.scalar(
        select(SalaryPayment).where(
            SalaryPayment.id == payment_id,
            SalaryPayment.user_id == user_id,
        )
    )
    if payment is None:
        raise SalaryPaymentNotFoundError
    return payment


def confirm_salary_payment(
    db: Session,
    user_id: uuid.UUID,
    payment_id: uuid.UUID,
    transfer_provider: BeneficiaryTransferProvider,
) -> SalaryPayment:
    payment = get_salary_payment(db, user_id, payment_id)
    salary_account = db.scalar(
        select(SalaryAccount)
        .where(
            SalaryAccount.id == payment.salary_account_id,
            SalaryAccount.user_id == user_id,
        )
        .with_for_update()
    )
    if salary_account is None:
        raise SalaryPaymentNotFoundError

    payment = db.scalar(
        select(SalaryPayment)
        .where(
            SalaryPayment.id == payment_id,
            SalaryPayment.user_id == user_id,
        )
        .with_for_update()
    )
    if payment is None:
        raise SalaryPaymentNotFoundError

    if payment.status == SalaryPaymentStatus.CONFIRMED.value:
        return payment

    if payment.status != SalaryPaymentStatus.PENDING.value:
        raise SalaryPaymentTransitionError(
            "Only pending salary payments can be confirmed"
        )

    if salary_account.status != SalaryAccountStatus.ACTIVE.value:
        raise SalaryPaymentTransitionError(
            "Salary account must be active to confirm salary payments"
        )

    payment.status = SalaryPaymentStatus.CONFIRMED.value
    payment.confirmed_at = datetime.now(timezone.utc)

    receipts_account = ledger.system_salary_receipts_account(
        db,
        payment.currency,
    )
    salary_ledger_account = ledger.salary_account_ledger_account(
        db,
        salary_account,
    )
    ledger.post_journal(
        db,
        description="Confirmed salary payment receipt",
        reference_type="salary_payment",
        reference_id=payment.id,
        currency=payment.currency,
        idempotency_key=f"salary-receipt:{payment.id}",
        lines=(
            ledger.PostingLine(
                account=receipts_account,
                direction=LedgerDirection.DEBIT,
                amount=payment.amount,
            ),
            ledger.PostingLine(
                account=salary_ledger_account,
                direction=LedgerDirection.CREDIT,
                amount=payment.amount,
            ),
        ),
    )

    from app.services.split_executions import execute_automatic

    execute_automatic(db, payment, transfer_provider)

    record_audit(
        db,
        user_id=user_id,
        action="salary_payment.confirmed",
        entity_type="salary_payment",
        entity_id=payment.id,
        details={"amount": payment.amount, "currency": payment.currency},
    )

    db.commit()
    db.refresh(payment)
    return payment


def _find_salary_payment_by_provider_event(
    db: Session,
    provider: str,
    provider_event_id: str,
    provider_transaction_reference: str,
) -> SalaryPayment | None:
    by_event = db.scalar(
        select(SalaryPayment).where(
            SalaryPayment.provider == provider,
            SalaryPayment.provider_event_id == provider_event_id,
        )
    )
    by_transaction = db.scalar(
        select(SalaryPayment).where(
            SalaryPayment.provider == provider,
            SalaryPayment.provider_transaction_reference
            == provider_transaction_reference,
        )
    )

    if (
        by_event is not None
        and by_transaction is not None
        and by_event.id != by_transaction.id
    ):
        raise SalaryPaymentEventConflictError(
            "Provider event identifiers refer to different salary payments"
        )

    return by_event or by_transaction


def _validate_matching_salary_payment(
    payment: SalaryPayment,
    salary_account: SalaryAccount,
    event: VerifiedSalaryPaymentEvent,
) -> None:
    if (
        payment.salary_account_id != salary_account.id
        or payment.provider != event.provider
        or payment.provider_transaction_reference
        != event.provider_transaction_reference
        or payment.provider_event_id != event.provider_event_id
        or payment.amount != event.amount
        or payment.currency != event.currency
    ):
        raise SalaryPaymentEventConflictError(
            "Provider event conflicts with an existing salary payment"
        )


def process_verified_salary_payment(
    db: Session,
    event: VerifiedSalaryPaymentEvent,
    transfer_provider: BeneficiaryTransferProvider,
) -> SalaryPayment:
    salary_account = db.scalar(
        select(SalaryAccount).where(
            SalaryAccount.provider == event.provider,
            SalaryAccount.account_number == event.salary_account_number,
        )
    )
    if salary_account is None:
        raise SalaryPaymentValidationError(
            "No salary account matches the verified provider event"
        )

    existing = _find_salary_payment_by_provider_event(
        db,
        event.provider,
        event.provider_event_id,
        event.provider_transaction_reference,
    )
    if existing is not None:
        _validate_matching_salary_payment(existing, salary_account, event)
        if existing.status == SalaryPaymentStatus.CONFIRMED.value:
            return existing
        if existing.status != SalaryPaymentStatus.PENDING.value:
            raise SalaryPaymentTransitionError(
                "Only pending salary payments can be confirmed"
            )
        return confirm_salary_payment(
            db,
            salary_account.user_id,
            existing.id,
            transfer_provider,
        )

    data = SalaryPaymentCreate(
        provider=event.provider,
        provider_transaction_reference=(
            event.provider_transaction_reference
        ),
        provider_event_id=event.provider_event_id,
        amount=event.amount,
        currency=event.currency,
        expected_salary_day=event.expected_salary_day,
    )

    try:
        payment = create_salary_payment(db, salary_account.user_id, data)
    except DuplicateSalaryPaymentError:
        existing = _find_salary_payment_by_provider_event(
            db,
            event.provider,
            event.provider_event_id,
            event.provider_transaction_reference,
        )
        if existing is None:
            raise
        _validate_matching_salary_payment(existing, salary_account, event)
        if existing.status == SalaryPaymentStatus.CONFIRMED.value:
            return existing
        if existing.status != SalaryPaymentStatus.PENDING.value:
            raise SalaryPaymentTransitionError(
                "Only pending salary payments can be confirmed"
            )
        return confirm_salary_payment(
            db,
            salary_account.user_id,
            existing.id,
            transfer_provider,
        )

    return confirm_salary_payment(
        db,
        salary_account.user_id,
        payment.id,
        transfer_provider,
    )
