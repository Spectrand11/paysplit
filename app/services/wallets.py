import uuid
from enum import Enum

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.wallet import Wallet
from app.schemas.wallets import WalletCreate, WalletUpdate


class WalletNotFoundError(Exception):
    pass


def create_wallet(
    db: Session,
    user_id: uuid.UUID,
    data: WalletCreate,
) -> Wallet:
    wallet = Wallet(
        user_id=user_id,
        name=data.name,
        category=data.category.value,
        target_amount=data.target_amount,
        currency=data.currency.value,
    )
    db.add(wallet)
    db.commit()
    db.refresh(wallet)
    return wallet


def list_wallets(db: Session, user_id: uuid.UUID) -> list[Wallet]:
    wallets = db.scalars(
        select(Wallet)
        .where(Wallet.user_id == user_id, Wallet.is_active.is_(True))
        .order_by(Wallet.created_at.desc())
    )
    return list(wallets.all())


def get_wallet(
    db: Session,
    user_id: uuid.UUID,
    wallet_id: uuid.UUID,
) -> Wallet:
    wallet = db.scalar(
        select(Wallet).where(
            Wallet.id == wallet_id,
            Wallet.user_id == user_id,
            Wallet.is_active.is_(True),
        )
    )
    if wallet is None:
        raise WalletNotFoundError
    return wallet


def update_wallet(
    db: Session,
    user_id: uuid.UUID,
    wallet_id: uuid.UUID,
    data: WalletUpdate,
) -> Wallet:
    wallet = get_wallet(db, user_id, wallet_id)
    updates = data.model_dump(exclude_unset=True)

    for field, value in updates.items():
        if isinstance(value, Enum):
            value = value.value
        setattr(wallet, field, value)

    if updates:
        db.commit()
        db.refresh(wallet)

    return wallet


def deactivate_wallet(
    db: Session,
    user_id: uuid.UUID,
    wallet_id: uuid.UUID,
) -> None:
    wallet = get_wallet(db, user_id, wallet_id)
    wallet.is_active = False
    db.commit()
