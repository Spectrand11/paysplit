from app.core.security import create_access_token, hash_password
from app.models.beneficiary import Beneficiary
from app.models.user import User
from app.models.wallet import Wallet

PASSWORD = "correct horse battery staple"


def create_user(
    db_session,
    email: str,
    full_name: str = "Test User",
) -> tuple[User, dict[str, str]]:
    user = User(
        email=email,
        password_hash=hash_password(PASSWORD),
        full_name=full_name,
        is_verified=True,
    )
    db_session.add(user)
    db_session.commit()
    db_session.refresh(user)

    token, _ = create_access_token(user.id)
    return user, {"Authorization": f"Bearer {token}"}


def create_wallet(
    db_session,
    user: User,
    name: str,
    *,
    is_active: bool = True,
) -> Wallet:
    wallet = Wallet(
        user_id=user.id,
        name=name,
        category="savings",
        target_amount=None,
        currency="NGN",
        is_active=is_active,
    )
    db_session.add(wallet)
    db_session.commit()
    db_session.refresh(wallet)
    return wallet


def create_beneficiary(
    db_session,
    user: User,
    name: str,
    account_number: str,
    *,
    is_active: bool = True,
) -> Beneficiary:
    beneficiary = Beneficiary(
        user_id=user.id,
        name=name,
        bank_name="GTBank",
        bank_code="058",
        account_number=account_number,
        currency="NGN",
        is_active=is_active,
    )
    db_session.add(beneficiary)
    db_session.commit()
    db_session.refresh(beneficiary)
    return beneficiary
