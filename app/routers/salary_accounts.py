from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from app.core.dependencies import get_current_user
from app.core.errors import AppError
from app.db.session import get_db
from app.domain.wallets import Currency
from app.models.user import User
from app.providers.salary_accounts import (
    SalaryAccountProvider,
    get_salary_account_provider,
)
from app.schemas.common import ErrorResponse
from app.schemas.salary_accounts import (
    SalaryAccountCreate,
    SalaryAccountResponse,
)
from app.services.salary_accounts import (
    SalaryAccountExistsError,
    SalaryAccountNotFoundError,
    SalaryAccountProvisioningError,
    get_salary_account,
    provision_salary_account,
)

router = APIRouter(prefix="/salary-accounts", tags=["salary-accounts"])

AUTH_RESPONSES = {401: {"model": ErrorResponse}}
NOT_FOUND_RESPONSES = {404: {"model": ErrorResponse}}
CONFLICT_RESPONSES = {409: {"model": ErrorResponse}}


@router.post(
    "",
    response_model=SalaryAccountResponse,
    status_code=status.HTTP_201_CREATED,
    responses={
        **AUTH_RESPONSES,
        **CONFLICT_RESPONSES,
        502: {"model": ErrorResponse},
    },
)
def provision_salary_account_endpoint(
    payload: SalaryAccountCreate | None = None,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    provider: SalaryAccountProvider = Depends(
        get_salary_account_provider
    ),
) -> SalaryAccountResponse:
    try:
        salary_account = provision_salary_account(
            db,
            current_user,
            provider,
            payload.currency.value if payload else Currency.NGN.value,
        )
    except SalaryAccountExistsError as exc:
        raise AppError(
            "A salary account already exists for this user",
            status_code=status.HTTP_409_CONFLICT,
            code="salary_account_exists",
        ) from exc
    except SalaryAccountProvisioningError as exc:
        raise AppError(
            "Salary account provisioning failed",
            status_code=status.HTTP_502_BAD_GATEWAY,
            code="salary_account_provisioning_failed",
        ) from exc

    return SalaryAccountResponse.model_validate(salary_account)


@router.get(
    "",
    response_model=SalaryAccountResponse,
    responses={**AUTH_RESPONSES, **NOT_FOUND_RESPONSES},
)
@router.get(
    "/me",
    response_model=SalaryAccountResponse,
    responses={**AUTH_RESPONSES, **NOT_FOUND_RESPONSES},
)
def get_salary_account_endpoint(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> SalaryAccountResponse:
    try:
        salary_account = get_salary_account(db, current_user.id)
    except SalaryAccountNotFoundError as exc:
        raise AppError(
            "Salary account not found",
            status_code=status.HTTP_404_NOT_FOUND,
            code="salary_account_not_found",
        ) from exc

    return SalaryAccountResponse.model_validate(salary_account)
