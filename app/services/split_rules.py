import uuid
from decimal import Decimal
from enum import Enum

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.domain.split_rules import PRIORITY_MAX, PRIORITY_MIN, SplitAllocationType
from app.models.beneficiary import Beneficiary
from app.models.split_rule import SplitRule
from app.models.wallet import Wallet
from app.schemas.split_rules import SplitRuleCreate, SplitRuleUpdate


class SplitRuleNotFoundError(Exception):
    pass


class SplitRuleValidationError(Exception):
    pass


class DuplicateSplitRuleError(Exception):
    pass


def _commit(db: Session) -> None:
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        sqlstate = getattr(exc.orig, "sqlstate", None)
        if sqlstate is None:
            sqlstate = getattr(exc.orig, "pgcode", None)
        if sqlstate == "23505":
            raise DuplicateSplitRuleError from exc
        raise


def _value(value: Enum | str) -> str:
    if isinstance(value, Enum):
        return value.value
    return value


def _validate_destination(
    db: Session,
    user_id: uuid.UUID,
    wallet_id: uuid.UUID | None,
    beneficiary_id: uuid.UUID | None,
) -> None:
    if wallet_id is not None:
        destination_id = db.scalar(
            select(Wallet.id).where(
                Wallet.id == wallet_id,
                Wallet.user_id == user_id,
                Wallet.is_active.is_(True),
            )
        )
    else:
        destination_id = db.scalar(
            select(Beneficiary.id).where(
                Beneficiary.id == beneficiary_id,
                Beneficiary.user_id == user_id,
                Beneficiary.is_active.is_(True),
            )
        )

    if destination_id is None:
        raise SplitRuleValidationError(
            "Destination must belong to the user and be active"
        )


def create_split_rule(
    db: Session,
    user_id: uuid.UUID,
    data: SplitRuleCreate,
) -> SplitRule:
    _validate_destination(
        db,
        user_id,
        data.wallet_id,
        data.beneficiary_id,
    )

    split_rule = SplitRule(
        user_id=user_id,
        wallet_id=data.wallet_id,
        beneficiary_id=data.beneficiary_id,
        allocation_type=data.allocation_type.value,
        fixed_amount=data.fixed_amount,
        percentage=data.percentage,
        priority=data.priority,
    )
    db.add(split_rule)
    _commit(db)
    db.refresh(split_rule)
    return split_rule


def list_split_rules(
    db: Session,
    user_id: uuid.UUID,
) -> list[SplitRule]:
    split_rules = db.scalars(
        select(SplitRule)
        .where(
            SplitRule.user_id == user_id,
            SplitRule.is_active.is_(True),
        )
        .order_by(SplitRule.priority.asc(), SplitRule.created_at.asc())
    )
    return list(split_rules.all())


def get_split_rule(
    db: Session,
    user_id: uuid.UUID,
    split_rule_id: uuid.UUID,
) -> SplitRule:
    split_rule = db.scalar(
        select(SplitRule).where(
            SplitRule.id == split_rule_id,
            SplitRule.user_id == user_id,
            SplitRule.is_active.is_(True),
        )
    )
    if split_rule is None:
        raise SplitRuleNotFoundError
    return split_rule


def update_split_rule(
    db: Session,
    user_id: uuid.UUID,
    split_rule_id: uuid.UUID,
    data: SplitRuleUpdate,
) -> SplitRule:
    split_rule = get_split_rule(db, user_id, split_rule_id)
    updates = data.model_dump(exclude_unset=True)

    if "wallet_id" in updates or "beneficiary_id" in updates:
        wallet_id = updates.get("wallet_id")
        beneficiary_id = updates.get("beneficiary_id")
    else:
        wallet_id = split_rule.wallet_id
        beneficiary_id = split_rule.beneficiary_id

    _validate_destination(db, user_id, wallet_id, beneficiary_id)

    current_type = split_rule.allocation_type
    allocation_type = _value(updates.get("allocation_type", current_type))

    if allocation_type == SplitAllocationType.FIXED.value:
        if updates.get("percentage") is not None:
            raise SplitRuleValidationError(
                "Fixed rules must not include percentage"
            )

        if "fixed_amount" in updates:
            fixed_amount = updates["fixed_amount"]
        elif current_type == SplitAllocationType.FIXED.value:
            fixed_amount = split_rule.fixed_amount
        else:
            fixed_amount = None

        if fixed_amount is None or fixed_amount <= 0:
            raise SplitRuleValidationError(
                "Fixed rules require a positive fixed_amount"
            )

        percentage = None
    else:
        if updates.get("fixed_amount") is not None:
            raise SplitRuleValidationError(
                "Percentage rules must not include fixed_amount"
            )

        if "percentage" in updates:
            percentage = updates["percentage"]
        elif current_type == SplitAllocationType.PERCENTAGE.value:
            percentage = split_rule.percentage
        else:
            percentage = None

        if (
            percentage is None
            or percentage <= Decimal("0")
            or percentage > Decimal("100")
        ):
            raise SplitRuleValidationError(
                "Percentage rules require percentage above 0 and at most 100"
            )

        fixed_amount = None

    priority = updates.get("priority", split_rule.priority)
    if priority < PRIORITY_MIN or priority > PRIORITY_MAX:
        raise SplitRuleValidationError(
            f"Priority must be between {PRIORITY_MIN} and {PRIORITY_MAX}"
        )

    split_rule.wallet_id = wallet_id
    split_rule.beneficiary_id = beneficiary_id
    split_rule.allocation_type = allocation_type
    split_rule.fixed_amount = fixed_amount
    split_rule.percentage = percentage
    split_rule.priority = priority

    _commit(db)
    db.refresh(split_rule)
    return split_rule


def deactivate_split_rule(
    db: Session,
    user_id: uuid.UUID,
    split_rule_id: uuid.UUID,
) -> None:
    split_rule = get_split_rule(db, user_id, split_rule_id)
    split_rule.is_active = False
    db.commit()
