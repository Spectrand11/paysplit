from fastapi import APIRouter, Depends, Header, status
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.errors import AppError
from app.db.session import get_db
from app.providers.salary_payments import (
    DevelopmentSalaryPaymentEventVerifier,
    SalaryPaymentEventVerificationError,
    SalaryPaymentEventVerifier,
)
from app.providers.transfers import (
    BeneficiaryTransferProvider,
    get_beneficiary_transfer_provider,
)
from app.schemas.common import ErrorResponse
from app.schemas.salary_payments import (
    SalaryPaymentConfirmationResponse,
    SalaryPaymentProviderEvent,
    SalaryPaymentResponse,
)
from app.schemas.split_executions import SplitExecutionResponse
from app.services.salary_payments import (
    DuplicateSalaryPaymentError,
    SalaryPaymentEventConflictError,
    SalaryPaymentTransitionError,
    SalaryPaymentValidationError,
    process_verified_salary_payment,
)
from app.services.split_executions import (
    get_automatic_execution_for_payment,
)

router = APIRouter(
    prefix="/provider/salary-payments",
    tags=["provider-salary-payments"],
)

PROVIDER_TOKEN_HEADER = "X-PaySplit-Provider-Token"


def get_salary_payment_event_verifier(
    settings: Settings = Depends(get_settings),
) -> SalaryPaymentEventVerifier:
    if (
        not settings.salary_payment_simulation_enabled
        or settings.environment not in {"development", "test"}
    ):
        raise AppError(
            "Salary payment provider verification is not configured",
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            code="salary_payment_verification_unavailable",
        )

    token = settings.salary_payment_simulation_token
    if token is None:
        raise AppError(
            "Salary payment provider verification is not configured",
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            code="salary_payment_verification_unavailable",
        )

    return DevelopmentSalaryPaymentEventVerifier(token.get_secret_value())


@router.post(
    "/events",
    response_model=SalaryPaymentConfirmationResponse,
    responses={
        401: {"model": ErrorResponse},
        409: {"model": ErrorResponse},
        422: {"model": ErrorResponse},
        503: {"model": ErrorResponse},
    },
    summary="Ingest a synthetic salary-payment event (development/test only)",
    description=(
        "Development and test simulation endpoint. It authenticates a shared "
        "simulation token, not a real bank or payment-provider signature. "
        "Production deployments must integrate a real webhook verifier here "
        "before accepting salary payments."
    ),
)
def ingest_salary_payment_event_endpoint(
    payload: SalaryPaymentProviderEvent,
    provider_token: str | None = Header(
        default=None,
        alias=PROVIDER_TOKEN_HEADER,
    ),
    verifier: SalaryPaymentEventVerifier = Depends(
        get_salary_payment_event_verifier
    ),
    db: Session = Depends(get_db),
    transfer_provider: BeneficiaryTransferProvider = Depends(
        get_beneficiary_transfer_provider
    ),
) -> SalaryPaymentConfirmationResponse:
    try:
        verified_event = verifier.verify(provider_token, payload)
    except SalaryPaymentEventVerificationError as exc:
        raise AppError(
            "Invalid salary payment provider event signature",
            status_code=status.HTTP_401_UNAUTHORIZED,
            code="invalid_provider_event_signature",
        ) from exc

    try:
        payment = process_verified_salary_payment(
            db,
            verified_event,
            transfer_provider,
        )
    except SalaryPaymentValidationError as exc:
        raise AppError(
            str(exc),
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            code="invalid_salary_payment_event",
        ) from exc
    except (
        SalaryPaymentEventConflictError,
        DuplicateSalaryPaymentError,
    ) as exc:
        raise AppError(
            "Salary payment event conflicts with an existing payment",
            status_code=status.HTTP_409_CONFLICT,
            code="salary_payment_event_conflict",
        ) from exc
    except SalaryPaymentTransitionError as exc:
        raise AppError(
            str(exc),
            status_code=status.HTTP_409_CONFLICT,
            code="invalid_salary_payment_transition",
        ) from exc

    execution = get_automatic_execution_for_payment(
        db,
        payment.user_id,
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
