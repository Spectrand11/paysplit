import uuid
from decimal import Decimal

import pytest
from sqlalchemy import func, select

from app.core.security import create_access_token, hash_password
from app.models.beneficiary import Beneficiary
from app.models.split_rule import SplitRule
from app.models.user import User
from app.models.wallet import Wallet

PASSWORD = "correct horse battery staple"


def create_split_rule_user(
    db_session,
    email: str,
) -> tuple[User, dict[str, str]]:
    user = User(
        email=email,
        password_hash=hash_password(PASSWORD),
        full_name="Split Rule User",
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


def create_split_rule(api, headers, wallet_id=None, beneficiary_id=None, **overrides):
    payload = {
        "allocation_type": "fixed",
        "fixed_amount": 10000,
        "priority": 1,
    }
    if wallet_id is not None:
        payload["wallet_id"] = str(wallet_id)
    if beneficiary_id is not None:
        payload["beneficiary_id"] = str(beneficiary_id)
    payload.update(overrides)
    return api.post("/split-rules", json=payload, headers=headers)


@pytest.fixture
def api(client, db_session, override_database):
    override_database(db_session)
    return client


@pytest.fixture
def split_rule_user(db_session):
    return create_split_rule_user(db_session, "split.rule.user@example.com")


@pytest.fixture
def active_wallet(db_session, split_rule_user):
    user, _ = split_rule_user
    return create_wallet(db_session, user, "Spending")


@pytest.fixture
def active_beneficiary(db_session, split_rule_user):
    user, _ = split_rule_user
    return create_beneficiary(
        db_session,
        user,
        "Alice",
        "0123456789",
    )


def test_create_fixed_wallet_rule(
    api,
    db_session,
    split_rule_user,
    active_wallet,
):
    user, headers = split_rule_user

    response = create_split_rule(
        api,
        headers,
        wallet_id=active_wallet.id,
        fixed_amount=150000,
        priority=10,
    )

    assert response.status_code == 201
    body = response.json()
    assert body["user_id"] == str(user.id)
    assert body["wallet_id"] == str(active_wallet.id)
    assert body["beneficiary_id"] is None
    assert body["allocation_type"] == "fixed"
    assert body["fixed_amount"] == 150000
    assert body["percentage"] is None
    assert body["priority"] == 10
    assert body["is_active"] is True
    assert body["created_at"]
    assert body["updated_at"]

    stored = db_session.get(SplitRule, uuid.UUID(body["id"]))
    assert stored is not None
    assert stored.user_id == user.id
    assert stored.wallet_id == active_wallet.id
    assert stored.fixed_amount == 150000


def test_create_percentage_beneficiary_rule(
    api,
    db_session,
    split_rule_user,
    active_beneficiary,
):
    _, headers = split_rule_user

    response = create_split_rule(
        api,
        headers,
        beneficiary_id=active_beneficiary.id,
        allocation_type="percentage",
        fixed_amount=None,
        percentage="25.50",
    )

    assert response.status_code == 201
    body = response.json()
    assert body["wallet_id"] is None
    assert body["beneficiary_id"] == str(active_beneficiary.id)
    assert body["allocation_type"] == "percentage"
    assert body["fixed_amount"] is None
    assert Decimal(str(body["percentage"])) == Decimal("25.50")

    stored = db_session.get(SplitRule, uuid.UUID(body["id"]))
    assert stored is not None
    assert stored.percentage == Decimal("25.50")


def test_list_get_and_update_split_rules(
    api,
    db_session,
    split_rule_user,
    active_wallet,
    active_beneficiary,
):
    user, headers = split_rule_user
    first = create_split_rule(
        api,
        headers,
        wallet_id=active_wallet.id,
        priority=2,
    ).json()
    second = create_split_rule(
        api,
        headers,
        beneficiary_id=active_beneficiary.id,
        allocation_type="percentage",
        fixed_amount=None,
        percentage="10.00",
        priority=1,
    ).json()

    list_response = api.get("/split-rules", headers=headers)

    assert list_response.status_code == 200
    listed = list_response.json()
    assert [rule["id"] for rule in listed] == [second["id"], first["id"]]

    get_response = api.get(f"/split-rules/{first['id']}", headers=headers)

    assert get_response.status_code == 200
    assert get_response.json() == first

    update_response = api.patch(
        f"/split-rules/{first['id']}",
        headers=headers,
        json={
            "fixed_amount": 250000,
            "priority": 5,
        },
    )

    assert update_response.status_code == 200
    updated = update_response.json()
    assert updated["fixed_amount"] == 250000
    assert updated["priority"] == 5

    type_switch = api.patch(
        f"/split-rules/{first['id']}",
        headers=headers,
        json={
            "allocation_type": "percentage",
            "percentage": "12.34",
        },
    )

    assert type_switch.status_code == 200
    switched = type_switch.json()
    assert switched["allocation_type"] == "percentage"
    assert switched["fixed_amount"] is None
    assert Decimal(str(switched["percentage"])) == Decimal("12.34")

    other_wallet = create_wallet(db_session, user, "Bills")
    destination_switch = api.patch(
        f"/split-rules/{first['id']}",
        headers=headers,
        json={"wallet_id": str(other_wallet.id)},
    )

    assert destination_switch.status_code == 200
    moved = destination_switch.json()
    assert moved["wallet_id"] == str(other_wallet.id)
    assert moved["beneficiary_id"] is None

    stored = db_session.get(SplitRule, uuid.UUID(first["id"]))
    assert stored is not None
    assert stored.wallet_id == other_wallet.id
    assert stored.beneficiary_id is None


def test_deactivate_and_recreate_split_rule(
    api,
    db_session,
    split_rule_user,
    active_wallet,
):
    _, headers = split_rule_user
    first = create_split_rule(api, headers, wallet_id=active_wallet.id).json()
    split_rule_id = uuid.UUID(first["id"])

    response = api.delete(f"/split-rules/{split_rule_id}", headers=headers)

    assert response.status_code == 204
    assert response.content == b""

    db_session.expire_all()
    stored = db_session.get(SplitRule, split_rule_id)
    assert stored is not None
    assert stored.is_active is False

    assert api.get(f"/split-rules/{split_rule_id}", headers=headers).status_code == 404
    assert api.get("/split-rules", headers=headers).json() == []
    assert (
        api.patch(
            f"/split-rules/{split_rule_id}",
            headers=headers,
            json={"priority": 2},
        ).status_code
        == 404
    )
    assert (
        api.delete(f"/split-rules/{split_rule_id}", headers=headers).status_code
        == 404
    )

    recreated = create_split_rule(api, headers, wallet_id=active_wallet.id)

    assert recreated.status_code == 201
    assert recreated.json()["id"] != first["id"]
    assert db_session.scalar(select(func.count()).select_from(SplitRule)) == 2
    assert (
        db_session.scalar(
            select(func.count())
            .select_from(SplitRule)
            .where(SplitRule.is_active.is_(True))
        )
        == 1
    )


def test_duplicate_active_rule_returns_conflict(
    api,
    db_session,
    split_rule_user,
    active_wallet,
    active_beneficiary,
):
    user, headers = split_rule_user
    wallet_rule = create_split_rule(
        api,
        headers,
        wallet_id=active_wallet.id,
    ).json()
    beneficiary_rule = create_split_rule(
        api,
        headers,
        beneficiary_id=active_beneficiary.id,
        priority=2,
    ).json()

    duplicate_create = create_split_rule(
        api,
        headers,
        wallet_id=active_wallet.id,
    )

    assert duplicate_create.status_code == 409
    assert duplicate_create.json()["error"]["code"] == "duplicate_split_rule"

    other_wallet = create_wallet(db_session, user, "Emergency")
    duplicate_update = api.patch(
        f"/split-rules/{beneficiary_rule['id']}",
        headers=headers,
        json={"wallet_id": str(active_wallet.id)},
    )

    assert duplicate_update.status_code == 409
    assert duplicate_update.json()["error"]["code"] == "duplicate_split_rule"

    db_session.expire_all()
    stored = db_session.get(SplitRule, uuid.UUID(beneficiary_rule["id"]))
    assert stored is not None
    assert stored.beneficiary_id == active_beneficiary.id
    assert stored.wallet_id is None
    assert db_session.scalar(select(func.count()).select_from(SplitRule)) == 2
    assert wallet_rule["wallet_id"] == str(active_wallet.id)
    assert other_wallet.id != active_wallet.id


def test_cross_user_split_rule_access_returns_404(
    api,
    db_session,
    split_rule_user,
    active_wallet,
):
    _, owner_headers = split_rule_user
    _, other_headers = create_split_rule_user(
        db_session,
        "other.split.rule.user@example.com",
    )
    split_rule = create_split_rule(
        api,
        owner_headers,
        wallet_id=active_wallet.id,
    ).json()
    split_rule_id = split_rule["id"]

    assert (
        api.get(f"/split-rules/{split_rule_id}", headers=other_headers).status_code
        == 404
    )
    assert (
        api.patch(
            f"/split-rules/{split_rule_id}",
            headers=other_headers,
            json={"priority": 3},
        ).status_code
        == 404
    )
    assert (
        api.delete(
            f"/split-rules/{split_rule_id}",
            headers=other_headers,
        ).status_code
        == 404
    )
    assert api.get("/split-rules", headers=other_headers).json() == []

    owner_response = api.get(
        f"/split-rules/{split_rule_id}",
        headers=owner_headers,
    )
    assert owner_response.status_code == 200
    assert owner_response.json()["id"] == split_rule_id


def test_destination_must_be_owned_and_active(
    api,
    db_session,
    split_rule_user,
):
    user, headers = split_rule_user
    other_user, _ = create_split_rule_user(
        db_session,
        "destination.owner@example.com",
    )
    inactive_wallet = create_wallet(
        db_session,
        user,
        "Inactive Wallet",
        is_active=False,
    )
    inactive_beneficiary = create_beneficiary(
        db_session,
        user,
        "Inactive Beneficiary",
        "1111111111",
        is_active=False,
    )
    other_wallet = create_wallet(db_session, other_user, "Other Wallet")
    other_beneficiary = create_beneficiary(
        db_session,
        other_user,
        "Other Beneficiary",
        "2222222222",
    )

    invalid_destinations = [
        {"wallet_id": str(inactive_wallet.id)},
        {"beneficiary_id": str(inactive_beneficiary.id)},
        {"wallet_id": str(other_wallet.id)},
        {"beneficiary_id": str(other_beneficiary.id)},
        {"wallet_id": str(uuid.uuid4())},
        {"beneficiary_id": str(uuid.uuid4())},
    ]

    for destination in invalid_destinations:
        response = create_split_rule(api, headers, **destination)
        assert response.status_code == 422
        assert response.json()["error"]["code"] == "invalid_split_rule"

    active_wallet = create_wallet(db_session, user, "Active Wallet")
    split_rule = create_split_rule(
        api,
        headers,
        wallet_id=active_wallet.id,
    ).json()

    update_response = api.patch(
        f"/split-rules/{split_rule['id']}",
        headers=headers,
        json={"beneficiary_id": str(other_beneficiary.id)},
    )

    assert update_response.status_code == 422
    assert update_response.json()["error"]["code"] == "invalid_split_rule"

    db_session.expire_all()
    stored = db_session.get(SplitRule, uuid.UUID(split_rule["id"]))
    assert stored is not None
    assert stored.wallet_id == active_wallet.id
    assert stored.beneficiary_id is None


def test_rule_requires_exactly_one_destination(
    api,
    split_rule_user,
    active_wallet,
    active_beneficiary,
):
    _, headers = split_rule_user

    both = create_split_rule(
        api,
        headers,
        wallet_id=active_wallet.id,
        beneficiary_id=active_beneficiary.id,
    )
    neither = create_split_rule(api, headers)

    assert both.status_code == 422
    assert neither.status_code == 422

    split_rule = create_split_rule(
        api,
        headers,
        wallet_id=active_wallet.id,
    ).json()

    update_both = api.patch(
        f"/split-rules/{split_rule['id']}",
        headers=headers,
        json={
            "wallet_id": str(active_wallet.id),
            "beneficiary_id": str(active_beneficiary.id),
        },
    )
    update_neither = api.patch(
        f"/split-rules/{split_rule['id']}",
        headers=headers,
        json={"wallet_id": None, "beneficiary_id": None},
    )

    assert update_both.status_code == 422
    assert update_neither.status_code == 422


@pytest.mark.parametrize(
    ("method", "path", "payload"),
    [
        ("post", "/split-rules", {}),
        ("get", "/split-rules", None),
        ("get", f"/split-rules/{uuid.uuid4()}", None),
        ("patch", f"/split-rules/{uuid.uuid4()}", {"priority": 2}),
        ("delete", f"/split-rules/{uuid.uuid4()}", None),
    ],
)
def test_split_rule_endpoints_require_authentication(client, method, path, payload):
    kwargs = {"json": payload} if payload is not None else {}
    response = client.request(method, path, **kwargs)

    assert response.status_code == 401
    assert response.json()["error"]["code"] == "invalid_authentication"


def test_create_split_rule_rejects_invalid_inputs(
    api,
    db_session,
    split_rule_user,
    active_wallet,
    active_beneficiary,
):
    _, headers = split_rule_user
    invalid_payloads = [
        {
            "wallet_id": str(active_wallet.id),
            "allocation_type": "fixed",
            "priority": 1,
        },
        {
            "wallet_id": str(active_wallet.id),
            "allocation_type": "fixed",
            "fixed_amount": 0,
            "priority": 1,
        },
        {
            "wallet_id": str(active_wallet.id),
            "allocation_type": "fixed",
            "fixed_amount": -100,
            "priority": 1,
        },
        {
            "wallet_id": str(active_wallet.id),
            "allocation_type": "fixed",
            "fixed_amount": 10000,
            "percentage": "10.00",
            "priority": 1,
        },
        {
            "beneficiary_id": str(active_beneficiary.id),
            "allocation_type": "percentage",
            "priority": 1,
        },
        {
            "beneficiary_id": str(active_beneficiary.id),
            "allocation_type": "percentage",
            "fixed_amount": None,
            "percentage": "0",
            "priority": 1,
        },
        {
            "beneficiary_id": str(active_beneficiary.id),
            "allocation_type": "percentage",
            "fixed_amount": None,
            "percentage": "-1",
            "priority": 1,
        },
        {
            "beneficiary_id": str(active_beneficiary.id),
            "allocation_type": "percentage",
            "fixed_amount": None,
            "percentage": "100.01",
            "priority": 1,
        },
        {
            "beneficiary_id": str(active_beneficiary.id),
            "allocation_type": "percentage",
            "fixed_amount": None,
            "percentage": "25.555",
            "priority": 1,
        },
        {
            "wallet_id": str(active_wallet.id),
            "allocation_type": "invalid",
            "fixed_amount": 10000,
            "priority": 1,
        },
        {
            "wallet_id": str(active_wallet.id),
            "allocation_type": "fixed",
            "fixed_amount": 10000,
            "priority": 0,
        },
        {
            "wallet_id": str(active_wallet.id),
            "allocation_type": "fixed",
            "fixed_amount": 10000,
            "priority": 11,
        },
        {
            "wallet_id": str(active_wallet.id),
            "allocation_type": "fixed",
            "fixed_amount": 10000,
            "user_id": str(uuid.uuid4()),
            "priority": 1,
        },
        {
            "wallet_id": str(active_wallet.id),
            "allocation_type": "fixed",
            "fixed_amount": 10000,
            "is_active": False,
            "priority": 1,
        },
    ]

    for payload in invalid_payloads:
        response = api.post("/split-rules", json=payload, headers=headers)
        assert response.status_code == 422

    missing_priority = {
        "wallet_id": str(active_wallet.id),
        "allocation_type": "fixed",
        "fixed_amount": 10000,
    }
    response = api.post("/split-rules", json=missing_priority, headers=headers)
    assert response.status_code == 422

    assert db_session.scalar(select(func.count()).select_from(SplitRule)) == 0


def test_update_split_rule_rejects_invalid_inputs(
    api,
    db_session,
    split_rule_user,
    active_wallet,
):
    _, headers = split_rule_user
    split_rule = create_split_rule(
        api,
        headers,
        wallet_id=active_wallet.id,
        fixed_amount=150000,
        priority=3,
    ).json()
    split_rule_id = split_rule["id"]
    invalid_payloads = [
        {"allocation_type": None},
        {"priority": None},
        {"priority": 0},
        {"priority": 11},
        {"fixed_amount": 0},
        {"fixed_amount": -1},
        {"fixed_amount": None},
        {"percentage": "25.00"},
        {"allocation_type": "percentage"},
        {"allocation_type": "percentage", "fixed_amount": 10000},
        {"user_id": str(uuid.uuid4())},
        {"is_active": False},
    ]

    for payload in invalid_payloads:
        response = api.patch(
            f"/split-rules/{split_rule_id}",
            headers=headers,
            json=payload,
        )
        assert response.status_code == 422

    db_session.expire_all()
    stored = db_session.get(SplitRule, uuid.UUID(split_rule_id))
    assert stored is not None
    assert stored.wallet_id == active_wallet.id
    assert stored.allocation_type == "fixed"
    assert stored.fixed_amount == 150000
    assert stored.percentage is None
    assert stored.priority == 3
