import uuid
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.beneficiary import Beneficiary
from app.schemas.beneficiaries import BeneficiaryCreate, BeneficiaryUpdate
from app.services.common import apply_enum_updates, commit_or_raise_duplicate


class BeneficiaryNotFoundError(Exception):
    pass


class DuplicateBeneficiaryError(Exception):
    pass


def create_beneficiary(
    db: Session,
    user_id: uuid.UUID,
    data: BeneficiaryCreate,
) -> Beneficiary:
    beneficiary = Beneficiary(
        user_id=user_id,
        name=data.name,
        bank_name=data.bank_name,
        bank_code=data.bank_code,
        account_number=data.account_number,
        currency=data.currency.value,
    )
    db.add(beneficiary)
    commit_or_raise_duplicate(db, DuplicateBeneficiaryError)
    db.refresh(beneficiary)
    return beneficiary


def list_beneficiaries(
    db: Session,
    user_id: uuid.UUID,
) -> list[Beneficiary]:
    beneficiaries = db.scalars(
        select(Beneficiary)
        .where(
            Beneficiary.user_id == user_id,
            Beneficiary.is_active.is_(True),
        )
        .order_by(Beneficiary.created_at.desc())
    )
    return list(beneficiaries.all())


def get_beneficiary(
    db: Session,
    user_id: uuid.UUID,
    beneficiary_id: uuid.UUID,
) -> Beneficiary:
    beneficiary = db.scalar(
        select(Beneficiary).where(
            Beneficiary.id == beneficiary_id,
            Beneficiary.user_id == user_id,
            Beneficiary.is_active.is_(True),
        )
    )
    if beneficiary is None:
        raise BeneficiaryNotFoundError
    return beneficiary


def update_beneficiary(
    db: Session,
    user_id: uuid.UUID,
    beneficiary_id: uuid.UUID,
    data: BeneficiaryUpdate,
) -> Beneficiary:
    beneficiary = get_beneficiary(db, user_id, beneficiary_id)
    updates = data.model_dump(exclude_unset=True)

    apply_enum_updates(beneficiary, updates)

    if updates:
        commit_or_raise_duplicate(db, DuplicateBeneficiaryError)
        db.refresh(beneficiary)

    return beneficiary


def deactivate_beneficiary(
    db: Session,
    user_id: uuid.UUID,
    beneficiary_id: uuid.UUID,
) -> None:
    beneficiary = get_beneficiary(db, user_id, beneficiary_id)
    beneficiary.is_active = False
    db.commit()
