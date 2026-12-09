import uuid

from fastapi import APIRouter, Depends, Response, status
from sqlalchemy.orm import Session

from app.core.dependencies import get_current_user
from app.core.errors import AppError
from app.db.session import get_db
from app.models.user import User
from app.schemas.beneficiaries import (
    BeneficiaryCreate,
    BeneficiaryResponse,
    BeneficiaryUpdate,
)
from app.schemas.common import ErrorResponse
from app.services.beneficiaries import (
    BeneficiaryNotFoundError,
    DuplicateBeneficiaryError,
    create_beneficiary,
    deactivate_beneficiary,
    get_beneficiary,
    list_beneficiaries,
    update_beneficiary,
)

router = APIRouter(prefix="/beneficiaries", tags=["beneficiaries"])

AUTH_RESPONSES = {401: {"model": ErrorResponse}}
NOT_FOUND_RESPONSES = {404: {"model": ErrorResponse}}
CONFLICT_RESPONSES = {409: {"model": ErrorResponse}}


@router.post(
    "",
    response_model=BeneficiaryResponse,
    status_code=status.HTTP_201_CREATED,
    responses={**AUTH_RESPONSES, **CONFLICT_RESPONSES},
)
def create_beneficiary_endpoint(
    payload: BeneficiaryCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> BeneficiaryResponse:
    try:
        beneficiary = create_beneficiary(db, current_user.id, payload)
    except DuplicateBeneficiaryError as exc:
        raise _duplicate_beneficiary() from exc

    return BeneficiaryResponse.model_validate(beneficiary)


@router.get(
    "",
    response_model=list[BeneficiaryResponse],
    responses=AUTH_RESPONSES,
)
def list_beneficiaries_endpoint(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[BeneficiaryResponse]:
    beneficiaries = list_beneficiaries(db, current_user.id)
    return [
        BeneficiaryResponse.model_validate(beneficiary)
        for beneficiary in beneficiaries
    ]


@router.get(
    "/{beneficiary_id}",
    response_model=BeneficiaryResponse,
    responses={**AUTH_RESPONSES, **NOT_FOUND_RESPONSES},
)
def get_beneficiary_endpoint(
    beneficiary_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> BeneficiaryResponse:
    try:
        beneficiary = get_beneficiary(db, current_user.id, beneficiary_id)
    except BeneficiaryNotFoundError as exc:
        raise _beneficiary_not_found() from exc

    return BeneficiaryResponse.model_validate(beneficiary)


@router.patch(
    "/{beneficiary_id}",
    response_model=BeneficiaryResponse,
    responses={
        **AUTH_RESPONSES,
        **NOT_FOUND_RESPONSES,
        **CONFLICT_RESPONSES,
    },
)
def update_beneficiary_endpoint(
    beneficiary_id: uuid.UUID,
    payload: BeneficiaryUpdate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> BeneficiaryResponse:
    try:
        beneficiary = update_beneficiary(
            db,
            current_user.id,
            beneficiary_id,
            payload,
        )
    except BeneficiaryNotFoundError as exc:
        raise _beneficiary_not_found() from exc
    except DuplicateBeneficiaryError as exc:
        raise _duplicate_beneficiary() from exc

    return BeneficiaryResponse.model_validate(beneficiary)


@router.delete(
    "/{beneficiary_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    responses={**AUTH_RESPONSES, **NOT_FOUND_RESPONSES},
)
def deactivate_beneficiary_endpoint(
    beneficiary_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Response:
    try:
        deactivate_beneficiary(db, current_user.id, beneficiary_id)
    except BeneficiaryNotFoundError as exc:
        raise _beneficiary_not_found() from exc

    return Response(status_code=status.HTTP_204_NO_CONTENT)


def _beneficiary_not_found() -> AppError:
    return AppError(
        "Beneficiary not found",
        status_code=status.HTTP_404_NOT_FOUND,
        code="beneficiary_not_found",
    )


def _duplicate_beneficiary() -> AppError:
    return AppError(
        "An active beneficiary with this bank code and account number "
        "already exists",
        status_code=status.HTTP_409_CONFLICT,
        code="duplicate_beneficiary",
    )
