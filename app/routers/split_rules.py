import uuid

from fastapi import APIRouter, Depends, Response, status
from sqlalchemy.orm import Session

from app.core.dependencies import get_verified_user
from app.core.errors import (
    conflict_error,
    not_found_error,
    validation_error,
)
from app.db.session import get_db
from app.models.user import User
from app.schemas.common import ErrorResponse
from app.schemas.split_rules import (
    SplitRuleCreate,
    SplitRuleResponse,
    SplitRuleUpdate,
)
from app.services.split_rules import (
    DuplicateSplitRuleError,
    SplitRuleNotFoundError,
    SplitRuleValidationError,
    create_split_rule,
    deactivate_split_rule,
    get_split_rule,
    list_split_rules,
    update_split_rule,
)

router = APIRouter(prefix="/split-rules", tags=["split-rules"])

AUTH_RESPONSES = {401: {"model": ErrorResponse}}
NOT_FOUND_RESPONSES = {404: {"model": ErrorResponse}}
CONFLICT_RESPONSES = {409: {"model": ErrorResponse}}


@router.post(
    "",
    response_model=SplitRuleResponse,
    status_code=status.HTTP_201_CREATED,
    responses={**AUTH_RESPONSES, **CONFLICT_RESPONSES},
)
def create_split_rule_endpoint(
    payload: SplitRuleCreate,
    current_user: User = Depends(get_verified_user),
    db: Session = Depends(get_db),
) -> SplitRuleResponse:
    try:
        split_rule = create_split_rule(db, current_user.id, payload)
    except SplitRuleValidationError as exc:
        raise validation_error(str(exc), "invalid_split_rule") from exc
    except DuplicateSplitRuleError as exc:
        raise conflict_error(
            "An active split rule already exists for this destination",
            "duplicate_split_rule",
        ) from exc

    return SplitRuleResponse.model_validate(split_rule)


@router.get(
    "",
    response_model=list[SplitRuleResponse],
    responses=AUTH_RESPONSES,
)
def list_split_rules_endpoint(
    current_user: User = Depends(get_verified_user),
    db: Session = Depends(get_db),
) -> list[SplitRuleResponse]:
    split_rules = list_split_rules(db, current_user.id)
    return [
        SplitRuleResponse.model_validate(split_rule)
        for split_rule in split_rules
    ]


@router.get(
    "/{split_rule_id}",
    response_model=SplitRuleResponse,
    responses={**AUTH_RESPONSES, **NOT_FOUND_RESPONSES},
)
def get_split_rule_endpoint(
    split_rule_id: uuid.UUID,
    current_user: User = Depends(get_verified_user),
    db: Session = Depends(get_db),
) -> SplitRuleResponse:
    try:
        split_rule = get_split_rule(db, current_user.id, split_rule_id)
    except SplitRuleNotFoundError as exc:
        raise not_found_error("Split rule", "split_rule_not_found") from exc

    return SplitRuleResponse.model_validate(split_rule)


@router.patch(
    "/{split_rule_id}",
    response_model=SplitRuleResponse,
    responses={
        **AUTH_RESPONSES,
        **NOT_FOUND_RESPONSES,
        **CONFLICT_RESPONSES,
    },
)
def update_split_rule_endpoint(
    split_rule_id: uuid.UUID,
    payload: SplitRuleUpdate,
    current_user: User = Depends(get_verified_user),
    db: Session = Depends(get_db),
) -> SplitRuleResponse:
    try:
        split_rule = update_split_rule(
            db,
            current_user.id,
            split_rule_id,
            payload,
        )
    except SplitRuleNotFoundError as exc:
        raise not_found_error("Split rule", "split_rule_not_found") from exc
    except SplitRuleValidationError as exc:
        raise validation_error(str(exc), "invalid_split_rule") from exc
    except DuplicateSplitRuleError as exc:
        raise conflict_error(
            "An active split rule already exists for this destination",
            "duplicate_split_rule",
        ) from exc

    return SplitRuleResponse.model_validate(split_rule)


@router.delete(
    "/{split_rule_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    responses={**AUTH_RESPONSES, **NOT_FOUND_RESPONSES},
)
def deactivate_split_rule_endpoint(
    split_rule_id: uuid.UUID,
    current_user: User = Depends(get_verified_user),
    db: Session = Depends(get_db),
) -> Response:
    try:
        deactivate_split_rule(db, current_user.id, split_rule_id)
    except SplitRuleNotFoundError as exc:
        raise not_found_error("Split rule", "split_rule_not_found") from exc

    return Response(status_code=status.HTTP_204_NO_CONTENT)
