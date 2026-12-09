import uuid

from fastapi import APIRouter, Depends, Response, status
from sqlalchemy.orm import Session

from app.core.dependencies import get_current_user
from app.core.errors import AppError
from app.db.session import get_db
from app.models.user import User
from app.schemas.common import ErrorResponse
from app.schemas.wallets import WalletCreate, WalletResponse, WalletUpdate
from app.services.ledger import wallet_balance, wallet_balances
from app.services.wallets import (
    WalletNotFoundError,
    create_wallet,
    deactivate_wallet,
    get_wallet,
    list_wallets,
    update_wallet,
)

router = APIRouter(prefix="/wallets", tags=["wallets"])

AUTH_RESPONSES = {401: {"model": ErrorResponse}}
WALLET_NOT_FOUND_RESPONSES = {404: {"model": ErrorResponse}}


@router.post(
    "",
    response_model=WalletResponse,
    status_code=status.HTTP_201_CREATED,
    responses=AUTH_RESPONSES,
)
def create_wallet_endpoint(
    payload: WalletCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> WalletResponse:
    wallet = create_wallet(db, current_user.id, payload)
    return _wallet_response(wallet, 0)


@router.get(
    "",
    response_model=list[WalletResponse],
    responses=AUTH_RESPONSES,
)
def list_wallets_endpoint(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[WalletResponse]:
    wallets = list_wallets(db, current_user.id)
    balances = wallet_balances(db, wallets)
    return [
        _wallet_response(wallet, balances.get(wallet.id, 0))
        for wallet in wallets
    ]


@router.get(
    "/{wallet_id}",
    response_model=WalletResponse,
    responses={**AUTH_RESPONSES, **WALLET_NOT_FOUND_RESPONSES},
)
def get_wallet_endpoint(
    wallet_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> WalletResponse:
    try:
        wallet = get_wallet(db, current_user.id, wallet_id)
    except WalletNotFoundError as exc:
        raise _wallet_not_found() from exc

    return _wallet_response(
        wallet,
        wallet_balance(db, wallet.id, wallet.currency),
    )


@router.patch(
    "/{wallet_id}",
    response_model=WalletResponse,
    responses={**AUTH_RESPONSES, **WALLET_NOT_FOUND_RESPONSES},
)
def update_wallet_endpoint(
    wallet_id: uuid.UUID,
    payload: WalletUpdate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> WalletResponse:
    try:
        wallet = update_wallet(db, current_user.id, wallet_id, payload)
    except WalletNotFoundError as exc:
        raise _wallet_not_found() from exc

    return _wallet_response(
        wallet,
        wallet_balance(db, wallet.id, wallet.currency),
    )


@router.delete(
    "/{wallet_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    responses={**AUTH_RESPONSES, **WALLET_NOT_FOUND_RESPONSES},
)
def deactivate_wallet_endpoint(
    wallet_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Response:
    try:
        deactivate_wallet(db, current_user.id, wallet_id)
    except WalletNotFoundError as exc:
        raise _wallet_not_found() from exc

    return Response(status_code=status.HTTP_204_NO_CONTENT)


def _wallet_response(wallet, balance: int) -> WalletResponse:
    response = WalletResponse.model_validate(wallet)
    response.balance = balance
    return response


def _wallet_not_found() -> AppError:
    return AppError(
        "Wallet not found",
        status_code=status.HTTP_404_NOT_FOUND,
        code="wallet_not_found",
    )
