import uuid

from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from app.core.dependencies import get_current_user
from app.core.errors import AppError
from app.db.session import get_db
from app.models.user import User
from app.providers.transfers import (
    BeneficiaryTransferProvider,
    get_beneficiary_transfer_provider,
)
from app.schemas.common import ErrorResponse
from app.schemas.salary_payments import (
    SalaryPaymentConfirmationResponse,
    SalaryPaymentCreate,
    SalaryPaymentResponse,
)
from app.schemas.split_executions import (
    ManualSplitExecutionRequest,
    SplitExecutionPreviewResponse,
    SplitExecutionResponse,
    SplitPreviewAllocationResponse,
)
from app.services.salary_payments import (
    DuplicateSalaryPaymentError,
    SalaryPaymentNotFoundError,
    SalaryPaymentTransitionError,
    SalaryPaymentValidationError,
    confirm_salary_payment,
    create_salary_payment,
    get_salary_payment,
    list_salary_payments,
)
from app.services.split_executions import (
    SplitExecutionValidationError,
    execute_manual,
    get_automatic_execution_for_payment,
    list_split_executions,
    preview_split_execution,
)

router = APIRouter(prefix="/salary-payments", tags=["salary-payments"])

AUTH_RESPONSES = {401: {"model": ErrorResponse}}
NOT_FOUND_RESPONSES = {404: {"model": ErrorResponse}}
CONFLICT_RESPONSES = {409: {"model": ErrorResponse}}


@router.post(
    "",
    response_model=SalaryPaymentResponse,
    status_code=status.HTTP_201_CREATED,
    responses={
        **AUTH_RESPONSES,
        **CONFLICT_RESPONSES,
        422: {"model": ErrorResponse},
    },
)
def create_salary_payment_endpoint(
    payload: SalaryPaymentCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> SalaryPaymentResponse:
    try:
        payment = create_salary_payment(db, current_user.id, payload)
    except SalaryPaymentValidationError as exc:
        raise _invalid_salary_payment(str(exc)) from exc
    except DuplicateSalaryPaymentError as exc:
        raise AppError(
            "Salary payment already exists",
            status_code=status.HTTP_409_CONFLICT,
            code="duplicate_salary_payment",
        ) from exc

    return SalaryPaymentResponse.model_validate(payment)


@router.get(
    "",
    response_model=list[SalaryPaymentResponse],
    responses=AUTH_RESPONSES,
)
def list_salary_payments_endpoint(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[SalaryPaymentResponse]:
    return [
        SalaryPaymentResponse.model_validate(payment)
        for payment in list_salary_payments(db, current_user.id)
    ]


@router.get(
    "/{payment_id}",
    response_model=SalaryPaymentResponse,
    responses={**AUTH_RESPONSES, **NOT_FOUND_RESPONSES},
)
def get_salary_payment_endpoint(
    payment_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> SalaryPaymentResponse:
    try:
        payment = get_salary_payment(db, current_user.id, payment_id)
    except SalaryPaymentNotFoundError as exc:
        raise _payment_not_found() from exc

    return SalaryPaymentResponse.model_validate(payment)


@router.post(
    "/{payment_id}/confirm",
    response_model=SalaryPaymentConfirmationResponse,
    responses={
        **AUTH_RESPONSES,
        **NOT_FOUND_RESPONSES,
        **CONFLICT_RESPONSES,
    },
)
def confirm_salary_payment_endpoint(
    payment_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    transfer_provider: BeneficiaryTransferProvider = Depends(
        get_beneficiary_transfer_provider
    ),
) -> SalaryPaymentConfirmationResponse:
    try:
        payment = confirm_salary_payment(
            db,
            current_user.id,
            payment_id,
            transfer_provider,
        )
    except SalaryPaymentNotFoundError as exc:
        raise _payment_not_found() from exc
    except SalaryPaymentTransitionError as exc:
        raise AppError(
            str(exc),
            status_code=status.HTTP_409_CONFLICT,
            code="invalid_salary_payment_transition",
        ) from exc

    execution = get_automatic_execution_for_payment(
        db,
        current_user.id,
        payment.id,
    )
    return SalaryPaymentConfirmationResponse(
        payment=SalaryPaymentResponse.model_validate(payment),
        execution=(
            SplitExecutionResponse.model_validate(execution)
            if execution is not None
            else None
        ),
    )


@router.get(
    "/{payment_id}/split-preview",
    response_model=SplitExecutionPreviewResponse,
    responses={
        **AUTH_RESPONSES,
        **NOT_FOUND_RESPONSES,
        422: {"model": ErrorResponse},
    },
)
def preview_split_execution_endpoint(
    payment_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> SplitExecutionPreviewResponse:
    try:
        plan = preview_split_execution(
            db,
            current_user.id,
            payment_id,
        )
    except SalaryPaymentNotFoundError as exc:
        raise _payment_not_found() from exc
    except SplitExecutionValidationError as exc:
        raise _invalid_split(str(exc)) from exc

    return SplitExecutionPreviewResponse(
        salary_payment_id=plan.salary_payment_id,
        currency=plan.currency,
        available_amount=plan.available_amount,
        proposed_total=plan.proposed_total,
        planned_total=plan.planned_total,
        remainder_amount=plan.remainder_amount,
        allocations=[
            SplitPreviewAllocationResponse(
                rule_id=item.rule.id,
                destination_type=item.destination_type,
                wallet_id=item.wallet.id if item.wallet else None,
                beneficiary_id=(
                    item.beneficiary.id if item.beneficiary else None
                ),
                rule_priority=item.rule.priority,
                rule_allocation_type=item.rule.allocation_type,
                rule_fixed_amount=item.rule.fixed_amount,
                rule_percentage=item.rule.percentage,
                destination_name=item.destination_name,
                proposed_amount=item.proposed_amount,
                planned_amount=item.planned_amount,
                skip_reason=item.skip_reason,
            )
            for item in plan.allocations
        ],
    )


@router.post(
    "/{payment_id}/split-executions",
    response_model=SplitExecutionResponse,
    status_code=status.HTTP_201_CREATED,
    responses={
        **AUTH_RESPONSES,
        **NOT_FOUND_RESPONSES,
        422: {"model": ErrorResponse},
    },
)
def execute_manual_split_endpoint(
    payment_id: uuid.UUID,
    payload: ManualSplitExecutionRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    transfer_provider: BeneficiaryTransferProvider = Depends(
        get_beneficiary_transfer_provider
    ),
) -> SplitExecutionResponse:
    try:
        execution = execute_manual(
            db,
            current_user.id,
            payment_id,
            payload.idempotency_key,
            transfer_provider,
        )
    except SalaryPaymentNotFoundError as exc:
        raise _payment_not_found() from exc
    except SplitExecutionValidationError as exc:
        raise _invalid_split(str(exc)) from exc

    return SplitExecutionResponse.model_validate(execution)


@router.get(
    "/{payment_id}/split-executions",
    response_model=list[SplitExecutionResponse],
    responses={**AUTH_RESPONSES, **NOT_FOUND_RESPONSES},
)
def list_payment_split_executions_endpoint(
    payment_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[SplitExecutionResponse]:
    try:
        get_salary_payment(db, current_user.id, payment_id)
    except SalaryPaymentNotFoundError as exc:
        raise _payment_not_found() from exc

    return [
        SplitExecutionResponse.model_validate(execution)
        for execution in list_split_executions(
            db,
            current_user.id,
            payment_id,
        )
    ]


def _payment_not_found() -> AppError:
    return AppError(
        "Salary payment not found",
        status_code=status.HTTP_404_NOT_FOUND,
        code="salary_payment_not_found",
    )


def _invalid_salary_payment(message: str) -> AppError:
    return AppError(
        message,
        status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
        code="invalid_salary_payment",
    )


def _invalid_split(message: str) -> AppError:
    return AppError(
        message,
        status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
        code="invalid_split_execution",
    )
