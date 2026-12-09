from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.dependencies import get_verified_user
from app.db.session import get_db
from app.models.user import User
from app.providers.transfers import (
    BeneficiaryTransferProvider,
    get_beneficiary_transfer_provider,
)
from app.schemas.common import ErrorResponse
from app.schemas.split_executions import ReconciliationResponse
from app.services.split_executions import reconcile_uncertain_transfers

router = APIRouter(
    prefix="/beneficiary-transfers",
    tags=["beneficiary-transfers"],
)

AUTH_RESPONSES = {401: {"model": ErrorResponse}}


@router.post(
    "/reconcile",
    response_model=ReconciliationResponse,
    responses=AUTH_RESPONSES,
)
def reconcile_beneficiary_transfers_endpoint(
    current_user: User = Depends(get_verified_user),
    db: Session = Depends(get_db),
    provider: BeneficiaryTransferProvider = Depends(
        get_beneficiary_transfer_provider
    ),
) -> ReconciliationResponse:
    counts = reconcile_uncertain_transfers(
        db,
        current_user.id,
        provider,
    )
    return ReconciliationResponse(**counts)
