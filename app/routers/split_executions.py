import uuid

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.core.dependencies import get_current_user
from app.core.errors import AppError
from app.db.session import get_db
from app.models.user import User
from app.schemas.common import ErrorResponse
from app.schemas.split_executions import SplitExecutionResponse
from app.services.split_executions import (
    SplitExecutionNotFoundError,
    get_split_execution,
    list_split_executions,
)

router = APIRouter(prefix="/split-executions", tags=["split-executions"])

AUTH_RESPONSES = {401: {"model": ErrorResponse}}
NOT_FOUND_RESPONSES = {404: {"model": ErrorResponse}}


@router.get(
    "",
    response_model=list[SplitExecutionResponse],
    responses=AUTH_RESPONSES,
)
def list_split_executions_endpoint(
    salary_payment_id: uuid.UUID | None = Query(default=None),
    salary_account_id: uuid.UUID | None = Query(default=None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[SplitExecutionResponse]:
    executions = list_split_executions(
        db,
        current_user.id,
        salary_payment_id,
        salary_account_id,
    )
    return [
        SplitExecutionResponse.model_validate(execution)
        for execution in executions
    ]


@router.get(
    "/{execution_id}",
    response_model=SplitExecutionResponse,
    responses={**AUTH_RESPONSES, **NOT_FOUND_RESPONSES},
)
def get_split_execution_endpoint(
    execution_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> SplitExecutionResponse:
    try:
        execution = get_split_execution(
            db,
            current_user.id,
            execution_id,
        )
    except SplitExecutionNotFoundError as exc:
        raise AppError(
            "Split execution not found",
            status_code=404,
            code="split_execution_not_found",
        ) from exc

    return SplitExecutionResponse.model_validate(execution)
