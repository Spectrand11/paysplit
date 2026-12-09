import uuid

import pytest
from sqlalchemy import func, select

from app.core.security import create_access_token, hash_password
from app.models.user import User
from app.models.wallet import Wallet
from app.schemas.wallets import WalletResponse

PASSWORD = "correct horse battery staple"


def create_wallet_user(db_session, email: str) -> tuple[User, dict[str, str]]:
    user = User(
        email=email,
        password_hash=hash_password(PASSWORD),
        full_name="Wallet User",
    )
    db_session.add(user)
    db_session.commit()
    db_session.refresh(user)

    token, _ = create_access_token(user.id)
    return user, {"Authorization": f"Bearer {token}"}


def create_wallet(api, headers, **overrides):
    payload = {
        "name": "Rent",
        "category": "bills",
        "target_amount": 150000,
        "currency": "NGN",
    }
    payload.update(overrides)
    return api.post("/wallets", json=payload, headers=headers)


@pytest.fixture
def api(client, db_session, override_database):
    override_database(db_session)
    return client


@pytest.fixture
def wallet_user(db_session):
    return create_wallet_user(db_session, "wallet.user@example.com")


def test_create_wallet(api, db_session, wallet_user):
    user, headers = wallet_user

    response = create_wallet(api, headers, name="  Rent  ")

    assert response.status_code == 201
    body = response.json()
    assert body["user_id"] == str(user.id)
    assert body["name"] == "Rent"
    assert body["category"] == "bills"
    assert body["target_amount"] == 150000
    assert body["currency"] == "NGN"
    assert body["is_active"] is True
    assert body["created_at"]
    assert body["updated_at"]
    assert "balance" not in body

    wallet = db_session.scalar(
        select(Wallet).where(Wallet.id == uuid.UUID(body["id"]))
    )
    assert wallet is not None
    assert wallet.user_id == user.id
    assert wallet.name == "Rent"
    assert not hasattr(wallet, "balance")


def test_list_and_get_wallets(api, wallet_user):
    _, headers = wallet_user
    first = create_wallet(api, headers, name="Rent").json()
    second = create_wallet(
        api,
        headers,
        name="Food",
        category="food",
        target_amount=None,
    ).json()

    list_response = api.get("/wallets", headers=headers)

    assert list_response.status_code == 200
    wallets = list_response.json()
    assert {wallet["id"] for wallet in wallets} == {first["id"], second["id"]}

    get_response = api.get(f"/wallets/{first['id']}", headers=headers)

    assert get_response.status_code == 200
    assert get_response.json() == first

    missing_response = api.get(f"/wallets/{uuid.uuid4()}", headers=headers)
    assert missing_response.status_code == 404
    assert missing_response.json()["error"]["code"] == "wallet_not_found"


def test_update_wallet(api, wallet_user):
    _, headers = wallet_user
    wallet = create_wallet(api, headers).json()

    response = api.patch(
        f"/wallets/{wallet['id']}",
        headers=headers,
        json={
            "name": "  Emergency Fund  ",
            "category": "savings",
            "target_amount": 250000,
        },
    )

    assert response.status_code == 200
    body = response.json()
    assert body["name"] == "Emergency Fund"
    assert body["category"] == "savings"
    assert body["target_amount"] == 250000
    assert body["currency"] == "NGN"

    clear_target = api.patch(
        f"/wallets/{wallet['id']}",
        headers=headers,
        json={"target_amount": None},
    )

    assert clear_target.status_code == 200
    assert clear_target.json()["target_amount"] is None
    assert clear_target.json()["name"] == "Emergency Fund"


def test_deactivate_wallet(api, db_session, wallet_user):
    _, headers = wallet_user
    wallet = create_wallet(api, headers).json()
    wallet_id = uuid.UUID(wallet["id"])

    response = api.delete(f"/wallets/{wallet_id}", headers=headers)

    assert response.status_code == 204
    assert response.content == b""

    db_session.expire_all()
    stored = db_session.get(Wallet, wallet_id)
    assert stored is not None
    assert stored.is_active is False

    assert api.get(f"/wallets/{wallet_id}", headers=headers).status_code == 404
    assert api.get("/wallets", headers=headers).json() == []
    assert (
        api.patch(
            f"/wallets/{wallet_id}",
            headers=headers,
            json={"name": "Ignored"},
        ).status_code
        == 404
    )
    assert api.delete(f"/wallets/{wallet_id}", headers=headers).status_code == 404


def test_cross_user_access_returns_404(api, db_session, wallet_user):
    _, owner_headers = wallet_user
    _, other_headers = create_wallet_user(db_session, "other.user@example.com")
    wallet = create_wallet(api, owner_headers).json()
    wallet_id = wallet["id"]

    assert (
        api.get(f"/wallets/{wallet_id}", headers=other_headers).status_code == 404
    )
    assert (
        api.patch(
            f"/wallets/{wallet_id}",
            headers=other_headers,
            json={"name": "Stolen"},
        ).status_code
        == 404
    )
    assert (
        api.delete(f"/wallets/{wallet_id}", headers=other_headers).status_code
        == 404
    )
    assert api.get("/wallets", headers=other_headers).json() == []

    owner_response = api.get(f"/wallets/{wallet_id}", headers=owner_headers)
    assert owner_response.status_code == 200
    assert owner_response.json()["name"] == "Rent"


@pytest.mark.parametrize(
    ("method", "path", "payload"),
    [
        ("post", "/wallets", {"name": "Rent", "category": "bills"}),
        ("get", "/wallets", None),
        ("get", f"/wallets/{uuid.uuid4()}", None),
        ("patch", f"/wallets/{uuid.uuid4()}", {"name": "Updated"}),
        ("delete", f"/wallets/{uuid.uuid4()}", None),
    ],
)
def test_wallet_endpoints_require_authentication(client, method, path, payload):
    kwargs = {"json": payload} if payload is not None else {}
    response = client.request(method, path, **kwargs)

    assert response.status_code == 401
    assert response.json()["error"]["code"] == "invalid_authentication"


def test_create_wallet_rejects_invalid_inputs(api, db_session, wallet_user):
    _, headers = wallet_user
    invalid_payloads = [
        {"name": "   ", "category": "bills"},
        {"name": "Rent", "category": "invalid"},
        {"name": "Rent", "category": "bills", "target_amount": -1},
        {"name": "Rent", "category": "bills", "currency": "USD"},
        {"name": "Rent", "category": "bills", "balance": 1000},
    ]

    for payload in invalid_payloads:
        response = api.post("/wallets", json=payload, headers=headers)
        assert response.status_code == 422

    assert db_session.scalar(select(func.count()).select_from(Wallet)) == 0


def test_update_wallet_rejects_invalid_inputs(api, db_session, wallet_user):
    _, headers = wallet_user
    wallet = create_wallet(api, headers).json()
    invalid_payloads = [
        {"name": "   "},
        {"name": None},
        {"category": "invalid"},
        {"category": None},
        {"target_amount": -1},
        {"currency": "USD"},
        {"currency": None},
        {"balance": 1000},
    ]

    for payload in invalid_payloads:
        response = api.patch(
            f"/wallets/{wallet['id']}",
            json=payload,
            headers=headers,
        )
        assert response.status_code == 422

    db_session.expire_all()
    stored = db_session.get(Wallet, uuid.UUID(wallet["id"]))
    assert stored is not None
    assert stored.name == "Rent"
    assert stored.category == "bills"
    assert stored.target_amount == 150000
    assert stored.currency == "NGN"


def test_wallet_has_no_mutable_balance_field():
    assert "balance" not in Wallet.__table__.columns
    assert not hasattr(Wallet, "balance")
    assert "balance" not in WalletResponse.model_fields
