import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from decimal import Decimal, ROUND_FLOOR

from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.domain.salary import (
    BeneficiaryTransferStatus,
    LedgerDirection,
    SplitAllocationStatus,
    SplitExecutionStatus,
    SplitExecutionTrigger,
    SalaryPaymentStatus,
    TransferResultStatus,
)
from app.models.beneficiary import Beneficiary
from app.models.beneficiary_transfer import BeneficiaryTransfer
from app.models.salary_account import SalaryAccount
from app.models.salary_payment import SalaryPayment
from app.models.split_execution import SplitAllocation, SplitExecution
from app.models.split_rule import SplitRule
from app.models.wallet import Wallet
from app.providers.errors import ProviderError
from app.providers.transfers import (
    BeneficiaryTransferProvider,
    BeneficiaryTransferRequest,
)
from app.services import ledger
from app.services.audit import record_audit
from app.services.salary_payments import get_salary_payment


class SplitExecutionNotFoundError(Exception):
    pass


class SplitExecutionValidationError(Exception):
    pass


class SplitExecutionIdempotencyConflictError(Exception):
    pass


@dataclass
class PlannedAllocation:
    rule: SplitRule
    destination_type: str
    wallet: Wallet | None
    beneficiary: Beneficiary | None
    proposed_amount: int
    planned_amount: int
    skip_reason: str | None = None

    @property
    def destination_name(self) -> str:
        if self.wallet is not None:
            return self.wallet.name
        assert self.beneficiary is not None
        return self.beneficiary.name

    @property
    def destination_bank_name(self) -> str | None:
        if self.beneficiary is not None:
            return self.beneficiary.bank_name
        return None

    @property
    def destination_bank_code(self) -> str | None:
        if self.beneficiary is not None:
            return self.beneficiary.bank_code
        return None

    @property
    def destination_account_number_masked(self) -> str | None:
        if self.beneficiary is not None:
            return self.beneficiary.account_number_masked
        return None

    @property
    def destination_account_number_snapshot(self) -> str | None:
        if self.beneficiary is not None:
            return self.beneficiary.account_number
        return None


@dataclass
class ExecutionPlan:
    salary_payment_id: uuid.UUID
    currency: str
    available_amount: int
    proposed_total: int
    planned_total: int
    remainder_amount: int
    allocations: list[PlannedAllocation] = field(default_factory=list)


def _percentage_amount(amount: int, percentage: Decimal) -> int:
    value = (
        Decimal(amount) * Decimal(percentage) / Decimal(100)
    ).to_integral_value(rounding=ROUND_FLOOR)
    return int(value)


def _destination_for_rule(
    db: Session,
    rule: SplitRule,
) -> tuple[str, Wallet | None, Beneficiary | None]:
    if rule.wallet_id is not None:
        return "wallet", db.get(Wallet, rule.wallet_id), None
    assert rule.beneficiary_id is not None
    return "beneficiary", None, db.get(Beneficiary, rule.beneficiary_id)


def _allocated_for_payment(
    db: Session,
    payment_id: uuid.UUID,
) -> int:
    total = db.scalar(
        select(func.coalesce(func.sum(SplitAllocation.actual_amount), 0))
        .join(
            SplitExecution,
            SplitExecution.id == SplitAllocation.execution_id,
        )
        .where(SplitExecution.salary_payment_id == payment_id)
    )
    return int(total or 0)


def _available_for_payment(
    db: Session,
    payment: SalaryPayment,
    salary_account: SalaryAccount,
) -> int:
    salary_balance = max(
        0,
        ledger.salary_account_balance(db, salary_account),
    )
    payment_remaining = max(
        0,
        payment.amount - _allocated_for_payment(db, payment.id),
    )
    return min(salary_balance, payment_remaining)


def _build_plan(
    db: Session,
    payment: SalaryPayment,
    salary_account: SalaryAccount,
) -> ExecutionPlan:
    available = _available_for_payment(db, payment, salary_account)
    remaining = available

    rules = db.scalars(
        select(SplitRule)
        .where(
            SplitRule.user_id == payment.user_id,
            SplitRule.is_active.is_(True),
        )
        .order_by(SplitRule.priority.asc(), SplitRule.created_at.asc())
    ).all()

    allocations: list[PlannedAllocation] = []
    proposed_total = 0

    for rule in rules:
        destination_type, wallet, beneficiary = _destination_for_rule(db, rule)

        if rule.allocation_type == "fixed":
            assert rule.fixed_amount is not None
            proposed = rule.fixed_amount
        else:
            assert rule.percentage is not None
            proposed = _percentage_amount(payment.amount, rule.percentage)

        proposed_total += proposed
        skip_reason: str | None = None
        planned = 0

        if wallet is None and beneficiary is None:
            skip_reason = "Destination no longer exists"
        elif wallet is not None and not wallet.is_active:
            skip_reason = "Destination wallet is inactive"
        elif beneficiary is not None and not beneficiary.is_active:
            skip_reason = "Destination beneficiary is inactive"
        elif (
            wallet is not None and wallet.currency != payment.currency
        ) or (
            beneficiary is not None
            and beneficiary.currency != payment.currency
        ):
            skip_reason = "Destination currency does not match salary payment"
        elif rule.allocation_type == "fixed":
            if remaining >= proposed:
                planned = proposed
                remaining -= proposed
            else:
                skip_reason = "Insufficient funds for fixed allocation"
        else:
            planned = min(remaining, proposed)
            remaining -= planned
            if planned == 0:
                skip_reason = "No available funds for percentage allocation"

        allocations.append(
            PlannedAllocation(
                rule=rule,
                destination_type=destination_type,
                wallet=wallet,
                beneficiary=beneficiary,
                proposed_amount=proposed,
                planned_amount=planned,
                skip_reason=skip_reason,
            )
        )

    planned_total = sum(item.planned_amount for item in allocations)
    return ExecutionPlan(
        salary_payment_id=payment.id,
        currency=payment.currency,
        available_amount=available,
        proposed_total=proposed_total,
        planned_total=planned_total,
        remainder_amount=available - planned_total,
        allocations=allocations,
    )


def preview_split_execution(
    db: Session,
    user_id: uuid.UUID,
    payment_id: uuid.UUID,
) -> ExecutionPlan:
    payment = get_salary_payment(db, user_id, payment_id)
    if payment.status != SalaryPaymentStatus.CONFIRMED.value:
        raise SplitExecutionValidationError(
            "Only confirmed salary payments can be split"
        )

    salary_account = db.scalar(
        select(SalaryAccount).where(
            SalaryAccount.id == payment.salary_account_id,
            SalaryAccount.user_id == user_id,
        )
    )
    if salary_account is None:
        raise SplitExecutionValidationError(
            "Salary account is required before splitting"
        )
    return _build_plan(db, payment, salary_account)


def _execution_status(
    allocations: list[SplitAllocation],
) -> SplitExecutionStatus:
    if not allocations:
        return SplitExecutionStatus.COMPLETED
    statuses = {allocation.status for allocation in allocations}
    proposed_total = sum(
        allocation.proposed_amount for allocation in allocations
    )
    allocated_total = sum(
        allocation.actual_amount for allocation in allocations
    )
    if statuses == {SplitAllocationStatus.SUCCEEDED.value}:
        if allocated_total == proposed_total:
            return SplitExecutionStatus.COMPLETED
        return SplitExecutionStatus.PARTIALLY_COMPLETED
    if allocated_total > 0:
        return SplitExecutionStatus.PARTIALLY_COMPLETED
    return SplitExecutionStatus.FAILED


def _failure_reason(allocations: list[SplitAllocation]) -> str | None:
    reasons = [
        allocation.failure_reason
        for allocation in allocations
        if allocation.failure_reason
    ]
    if not reasons:
        return None
    return "; ".join(dict.fromkeys(reasons))


def _refresh_execution_status(execution: SplitExecution) -> None:
    allocations = list(execution.allocations)
    execution.allocated_total = sum(
        allocation.actual_amount for allocation in allocations
    )
    execution.status = _execution_status(allocations).value
    execution.failure_reason = _failure_reason(allocations)


def _lock_salary_and_payment(
    db: Session,
    user_id: uuid.UUID,
    payment_id: uuid.UUID,
) -> tuple[SalaryPayment, SalaryAccount]:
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
        raise SplitExecutionValidationError("Salary account not found")

    payment = db.scalar(
        select(SalaryPayment)
        .where(
            SalaryPayment.id == payment_id,
            SalaryPayment.user_id == user_id,
        )
        .with_for_update()
    )
    if payment is None:
        raise SplitExecutionValidationError("Salary payment not found")
    return payment, salary_account


def _automatic_execution(
    db: Session,
    payment_id: uuid.UUID,
) -> SplitExecution | None:
    return db.scalar(
        select(SplitExecution)
        .options(selectinload(SplitExecution.allocations))
        .where(
            SplitExecution.salary_payment_id == payment_id,
            SplitExecution.trigger_type
            == SplitExecutionTrigger.AUTOMATIC.value,
        )
    )


def _execute_locked(
    db: Session,
    payment: SalaryPayment,
    salary_account: SalaryAccount,
    *,
    trigger: SplitExecutionTrigger,
    idempotency_key: str | None,
    transfer_provider: BeneficiaryTransferProvider,
) -> SplitExecution:
    plan = _build_plan(db, payment, salary_account)
    execution = SplitExecution(
        user_id=payment.user_id,
        salary_payment_id=payment.id,
        salary_account_id=salary_account.id,
        trigger_type=trigger.value,
        status=SplitExecutionStatus.COMPLETED.value,
        idempotency_key=idempotency_key,
        currency=payment.currency,
        proposed_total=plan.proposed_total,
        allocated_total=0,
        remainder_amount=plan.available_amount,
        completed_at=datetime.now(timezone.utc),
    )
    db.add(execution)
    db.flush()

    salary_ledger = ledger.salary_account_ledger_account(
        db,
        salary_account,
    )

    for planned in plan.allocations:
        assert (
            planned.wallet is not None
            or planned.beneficiary is not None
        )
        allocation = SplitAllocation(
            execution_id=execution.id,
            rule_id=planned.rule.id,
            destination_type=planned.destination_type,
            wallet_id=planned.wallet.id if planned.wallet else None,
            beneficiary_id=(
                planned.beneficiary.id if planned.beneficiary else None
            ),
            rule_priority=planned.rule.priority,
            rule_allocation_type=planned.rule.allocation_type,
            rule_fixed_amount=planned.rule.fixed_amount,
            rule_percentage=planned.rule.percentage,
            destination_name=planned.destination_name,
            destination_bank_name=planned.destination_bank_name,
            destination_bank_code=planned.destination_bank_code,
            destination_account_number_masked=(
                planned.destination_account_number_masked
            ),
            destination_account_number_snapshot=(
                planned.destination_account_number_snapshot
            ),
            proposed_amount=planned.proposed_amount,
            actual_amount=0,
            status=(
                SplitAllocationStatus.SKIPPED.value
                if planned.planned_amount == 0
                else SplitAllocationStatus.SUCCEEDED.value
            ),
            failure_reason=planned.skip_reason,
        )
        db.add(allocation)
        db.flush()

        if planned.planned_amount == 0:
            continue

        amount = planned.planned_amount
        if planned.wallet is not None:
            wallet_ledger = ledger.wallet_ledger_account(
                db,
                planned.wallet,
            )
            ledger.post_journal(
                db,
                description="Split allocation to wallet",
                reference_type="split_allocation",
                reference_id=allocation.id,
                currency=payment.currency,
                idempotency_key=f"split-reserve:{allocation.id}",
                lines=(
                    ledger.PostingLine(
                        account=salary_ledger,
                        direction=LedgerDirection.DEBIT,
                        amount=amount,
                    ),
                    ledger.PostingLine(
                        account=wallet_ledger,
                        direction=LedgerDirection.CREDIT,
                        amount=amount,
                    ),
                ),
            )
            allocation.actual_amount = amount
            allocation.status = SplitAllocationStatus.SUCCEEDED.value
            continue

        assert planned.beneficiary is not None
        clearing_account = ledger.beneficiary_clearing_account(
            db,
            planned.beneficiary,
        )
        ledger.post_journal(
            db,
            description="Reserve funds for beneficiary transfer",
            reference_type="split_allocation",
            reference_id=allocation.id,
            currency=payment.currency,
            idempotency_key=f"split-reserve:{allocation.id}",
            lines=(
                ledger.PostingLine(
                    account=salary_ledger,
                    direction=LedgerDirection.DEBIT,
                    amount=amount,
                ),
                ledger.PostingLine(
                    account=clearing_account,
                    direction=LedgerDirection.CREDIT,
                    amount=amount,
                ),
            ),
        )

        transfer = BeneficiaryTransfer(
            user_id=payment.user_id,
            beneficiary_id=planned.beneficiary.id,
            allocation_id=allocation.id,
            amount=amount,
            currency=payment.currency,
            provider=transfer_provider.provider_name,
            status=BeneficiaryTransferStatus.PENDING.value,
        )
        db.add(transfer)
        db.flush()

        try:
            result = transfer_provider.send_transfer(
                BeneficiaryTransferRequest(
                    reference=str(allocation.id),
                    amount=amount,
                    currency=payment.currency,
                    account_number=(
                        planned.beneficiary.account_number
                    ),
                    account_name=planned.beneficiary.name,
                    bank_code=planned.beneficiary.bank_code,
                    bank_name=planned.beneficiary.bank_name,
                    narration="PaySplit salary split",
                )
            )
        except ProviderError:
            result = None

        if result is not None and (
            result.status is TransferResultStatus.SUCCEEDED
        ):
            transfer.status = BeneficiaryTransferStatus.SUCCEEDED.value
            transfer.provider_reference = result.provider_reference
            transfer.resolved_at = datetime.now(timezone.utc)
            allocation.actual_amount = amount
            allocation.status = SplitAllocationStatus.SUCCEEDED.value
            receipts_account = ledger.system_salary_receipts_account(
                db,
                payment.currency,
            )
            ledger.post_journal(
                db,
                description="Settle successful beneficiary transfer",
                reference_type="split_allocation",
                reference_id=allocation.id,
                currency=payment.currency,
                idempotency_key=f"beneficiary-settle:{allocation.id}",
                lines=(
                    ledger.PostingLine(
                        account=clearing_account,
                        direction=LedgerDirection.DEBIT,
                        amount=amount,
                    ),
                    ledger.PostingLine(
                        account=receipts_account,
                        direction=LedgerDirection.CREDIT,
                        amount=amount,
                    ),
                ),
            )
        elif result is not None and (
            result.status is TransferResultStatus.FAILED
        ):
            transfer.status = BeneficiaryTransferStatus.FAILED.value
            transfer.provider_reference = result.provider_reference
            transfer.failure_reason = result.failure_reason
            transfer.resolved_at = datetime.now(timezone.utc)
            allocation.actual_amount = 0
            allocation.status = SplitAllocationStatus.FAILED.value
            allocation.failure_reason = (
                result.failure_reason or "Beneficiary transfer failed"
            )
            ledger.post_journal(
                db,
                description="Release funds after failed beneficiary transfer",
                reference_type="split_allocation",
                reference_id=allocation.id,
                currency=payment.currency,
                idempotency_key=f"split-release:{allocation.id}",
                lines=(
                    ledger.PostingLine(
                        account=clearing_account,
                        direction=LedgerDirection.DEBIT,
                        amount=amount,
                    ),
                    ledger.PostingLine(
                        account=salary_ledger,
                        direction=LedgerDirection.CREDIT,
                        amount=amount,
                    ),
                ),
            )
        else:
            transfer.status = BeneficiaryTransferStatus.UNCERTAIN.value
            if result is not None:
                transfer.provider_reference = result.provider_reference
                transfer.failure_reason = result.failure_reason
            else:
                transfer.failure_reason = (
                    "Beneficiary transfer provider unavailable"
                )
            allocation.actual_amount = amount
            allocation.status = SplitAllocationStatus.UNCERTAIN.value
            allocation.failure_reason = transfer.failure_reason

    db.flush()
    db.refresh(execution, attribute_names=["allocations"])
    _refresh_execution_status(execution)
    execution.remainder_amount = max(
        0,
        plan.available_amount - execution.allocated_total,
    )

    record_audit(
        db,
        user_id=payment.user_id,
        action="split_execution.completed",
        entity_type="split_execution",
        entity_id=execution.id,
        details={
            "trigger": trigger.value,
            "status": execution.status,
            "allocated_total": execution.allocated_total,
            "remainder_amount": execution.remainder_amount,
        },
    )
    db.flush()
    return execution


def execute_automatic(
    db: Session,
    payment: SalaryPayment,
    transfer_provider: BeneficiaryTransferProvider,
) -> SplitExecution:
    existing = _automatic_execution(db, payment.id)
    if existing is not None:
        return existing

    salary_account = db.scalar(
        select(SalaryAccount)
        .where(SalaryAccount.id == payment.salary_account_id)
        .with_for_update()
    )
    if salary_account is None:
        raise SplitExecutionValidationError("Salary account not found")

    payment = db.scalar(
        select(SalaryPayment)
        .where(SalaryPayment.id == payment.id)
        .with_for_update()
    )
    if payment is None:
        raise SplitExecutionValidationError("Salary payment not found")
    if payment.status != SalaryPaymentStatus.CONFIRMED.value:
        raise SplitExecutionValidationError(
            "Automatic split requires a confirmed salary payment"
        )

    return _execute_locked(
        db,
        payment,
        salary_account,
        trigger=SplitExecutionTrigger.AUTOMATIC,
        idempotency_key=None,
        transfer_provider=transfer_provider,
    )


def execute_manual(
    db: Session,
    user_id: uuid.UUID,
    payment_id: uuid.UUID,
    idempotency_key: str,
    transfer_provider: BeneficiaryTransferProvider,
) -> SplitExecution:
    idempotency_key = idempotency_key.strip()
    if not idempotency_key:
        raise SplitExecutionValidationError("Idempotency key is required")

    payment, salary_account = _lock_salary_and_payment(
        db,
        user_id,
        payment_id,
    )

    existing = db.scalar(
        select(SplitExecution)
        .options(selectinload(SplitExecution.allocations))
        .where(
            SplitExecution.user_id == user_id,
            SplitExecution.idempotency_key == idempotency_key,
        )
    )
    if existing is not None:
        if existing.salary_payment_id != payment_id:
            raise SplitExecutionIdempotencyConflictError(
                "Idempotency key was already used for another salary payment"
            )
        return existing

    if payment.status != SalaryPaymentStatus.CONFIRMED.value:
        raise SplitExecutionValidationError(
            "Only confirmed salary payments can be split"
        )
    if salary_account.status != "active":
        raise SplitExecutionValidationError(
            "Salary account must be active before splitting"
        )

    execution = _execute_locked(
        db,
        payment,
        salary_account,
        trigger=SplitExecutionTrigger.MANUAL,
        idempotency_key=idempotency_key,
        transfer_provider=transfer_provider,
    )
    db.commit()
    db.refresh(execution, attribute_names=["allocations"])
    return execution


def list_split_executions(
    db: Session,
    user_id: uuid.UUID,
    payment_id: uuid.UUID | None = None,
    salary_account_id: uuid.UUID | None = None,
) -> list[SplitExecution]:
    statement = (
        select(SplitExecution)
        .options(selectinload(SplitExecution.allocations))
        .where(SplitExecution.user_id == user_id)
        .order_by(SplitExecution.created_at.desc())
    )
    if payment_id is not None:
        statement = statement.where(
            SplitExecution.salary_payment_id == payment_id
        )
    if salary_account_id is not None:
        statement = statement.where(
            SplitExecution.salary_account_id == salary_account_id
        )
    return list(db.scalars(statement).all())


def get_split_execution(
    db: Session,
    user_id: uuid.UUID,
    execution_id: uuid.UUID,
) -> SplitExecution:
    execution = db.scalar(
        select(SplitExecution)
        .options(selectinload(SplitExecution.allocations))
        .where(
            SplitExecution.id == execution_id,
            SplitExecution.user_id == user_id,
        )
    )
    if execution is None:
        raise SplitExecutionNotFoundError
    return execution


def get_automatic_execution_for_payment(
    db: Session,
    user_id: uuid.UUID,
    payment_id: uuid.UUID,
) -> SplitExecution | None:
    return db.scalar(
        select(SplitExecution)
        .options(selectinload(SplitExecution.allocations))
        .where(
            SplitExecution.user_id == user_id,
            SplitExecution.salary_payment_id == payment_id,
            SplitExecution.trigger_type
            == SplitExecutionTrigger.AUTOMATIC.value,
        )
    )


def reconcile_uncertain_transfers(
    db: Session,
    user_id: uuid.UUID,
    transfer_provider: BeneficiaryTransferProvider,
) -> dict[str, int]:
    transfers = db.scalars(
        select(BeneficiaryTransfer)
        .where(
            BeneficiaryTransfer.user_id == user_id,
            BeneficiaryTransfer.status.in_(
                (
                    BeneficiaryTransferStatus.PENDING.value,
                    BeneficiaryTransferStatus.UNCERTAIN.value,
                )
            ),
        )
        .with_for_update()
    ).all()

    counts = {"checked": 0, "succeeded": 0, "failed": 0, "uncertain": 0}

    for transfer in transfers:
        if transfer.provider_reference is None:
            continue

        counts["checked"] += 1
        try:
            result = transfer_provider.get_transfer_status(
                transfer.provider_reference
            )
        except ProviderError:
            transfer.status = BeneficiaryTransferStatus.UNCERTAIN.value
            transfer.failure_reason = (
                "Beneficiary transfer provider unavailable during reconciliation"
            )
            counts["uncertain"] += 1
            continue

        allocation = db.get(SplitAllocation, transfer.allocation_id)
        if allocation is None:
            continue
        execution = db.get(SplitExecution, allocation.execution_id)
        if execution is None:
            continue

        if result.status is TransferResultStatus.SUCCEEDED:
            salary_account = db.scalar(
                select(SalaryAccount)
                .where(SalaryAccount.id == execution.salary_account_id)
                .with_for_update()
            )
            beneficiary = db.get(Beneficiary, transfer.beneficiary_id)
            if salary_account is None or beneficiary is None:
                continue
            clearing_account = ledger.beneficiary_clearing_account(
                db,
                beneficiary,
            )
            receipts_account = ledger.system_salary_receipts_account(
                db,
                transfer.currency,
            )
            ledger.post_journal(
                db,
                description=(
                    "Settle reconciled successful beneficiary transfer"
                ),
                reference_type="split_allocation",
                reference_id=allocation.id,
                currency=transfer.currency,
                idempotency_key=f"beneficiary-settle:{allocation.id}",
                lines=(
                    ledger.PostingLine(
                        account=clearing_account,
                        direction=LedgerDirection.DEBIT,
                        amount=allocation.actual_amount,
                    ),
                    ledger.PostingLine(
                        account=receipts_account,
                        direction=LedgerDirection.CREDIT,
                        amount=allocation.actual_amount,
                    ),
                ),
            )
            transfer.status = BeneficiaryTransferStatus.SUCCEEDED.value
            transfer.failure_reason = None
            transfer.resolved_at = datetime.now(timezone.utc)
            allocation.status = SplitAllocationStatus.SUCCEEDED.value
            allocation.failure_reason = None
            counts["succeeded"] += 1
        elif result.status is TransferResultStatus.FAILED:
            salary_account = db.scalar(
                select(SalaryAccount)
                .where(SalaryAccount.id == execution.salary_account_id)
                .with_for_update()
            )
            beneficiary = db.get(Beneficiary, transfer.beneficiary_id)
            if salary_account is None or beneficiary is None:
                continue

            if allocation.actual_amount > 0:
                salary_ledger = ledger.salary_account_ledger_account(
                    db,
                    salary_account,
                )
                clearing_account = ledger.beneficiary_clearing_account(
                    db,
                    beneficiary,
                )
                ledger.post_journal(
                    db,
                    description=(
                        "Release funds after reconciled failed "
                        "beneficiary transfer"
                    ),
                    reference_type="split_allocation",
                    reference_id=allocation.id,
                    currency=transfer.currency,
                    idempotency_key=f"split-release:{allocation.id}",
                    lines=(
                        ledger.PostingLine(
                            account=clearing_account,
                            direction=LedgerDirection.DEBIT,
                            amount=allocation.actual_amount,
                        ),
                        ledger.PostingLine(
                            account=salary_ledger,
                            direction=LedgerDirection.CREDIT,
                            amount=allocation.actual_amount,
                        ),
                    ),
                )
                execution.remainder_amount += allocation.actual_amount
                allocation.actual_amount = 0

            transfer.status = BeneficiaryTransferStatus.FAILED.value
            transfer.failure_reason = result.failure_reason
            transfer.resolved_at = datetime.now(timezone.utc)
            allocation.status = SplitAllocationStatus.FAILED.value
            allocation.failure_reason = (
                result.failure_reason or "Beneficiary transfer failed"
            )
            counts["failed"] += 1

        else:
            transfer.status = BeneficiaryTransferStatus.UNCERTAIN.value
            transfer.failure_reason = result.failure_reason
            counts["uncertain"] += 1

        db.flush()
        db.refresh(execution, attribute_names=["allocations"])
        _refresh_execution_status(execution)

    record_audit(
        db,
        user_id=user_id,
        action="beneficiary_transfers.reconciled",
        entity_type="beneficiary_transfer",
        entity_id=None,
        details=counts,
    )
    db.commit()
    return counts
