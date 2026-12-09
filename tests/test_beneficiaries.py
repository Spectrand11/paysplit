import uuid

import pytest
from sqlalchemy import func, select

from app.core.security import create_access_token, hash_password
from app.models.beneficiary import Beneficiary
from app.models.user import User
from app.schemas.beneficiaries import BeneficiaryResponse

PASSWORD = "correct horse battery staple"
ACCOUNT_NUMBER = "0123456789"
ACCOUNT_NUMBER_MASKED = "******6789"


def create_beneficiary_user(
    db_session,
    email: str,
) -> tuple[User, dict[str, str]]:
    user = User(
        email=email,
        password_hash=hash_password(PASSWORD),
        full_name="Beneficiary User",
    )
    db_session.add(user)
    db_session.commit()
    db_session.refresh(user)

    token, _ = create_access_token(user.id)
    return user, {"Authorization": f"Bearer {token}"}


def create_beneficiary(api, headers, **overrides):
    payload = {
        "name": "Alice",
        "bank_name": "GTBank",
        "bank_code": "058",
        "account_number": ACCOUNT_NUMBER,
        "currency": "NGN",
    }
    payload.update(overrides)
    return api.post("/beneficiaries", json=payload, headers=headers)


@pytest.fixture
def api(client, db_session, override_database):
    override_database(db_session)
    return client


@pytest.fixture
def beneficiary_user(db_session):
    return create_beneficiary_user(db_session, "beneficiary.user@example.com")


def test_create_beneficiary_masks_account_number(api, db_session, beneficiary_user):
    user, headers = beneficiary_user

    response = create_beneficiary(
        api,
        headers,
        name="  Alice  ",
        bank_name="  GTBank  ",
        bank_code="  058  ",
    )

    assert response.status_code == 201
    body = response.json()
    assert body["user_id"] == str(user.id)
    assert body["name"] == "Alice"
    assert body["bank_name"] == "GTBank"
    assert body["bank_code"] == "058"
    assert body["currency"] == "NGN"
    assert body["is_active"] is True
    assert body["account_number_masked"] == ACCOUNT_NUMBER_MASKED
    assert body["created_at"]
    assert body["updated_at"]
    assert "account_number" not in body
    assert "balance" not in body
    assert ACCOUNT_NUMBER not in response.text

    stored = db_session.scalar(
        select(Beneficiary).where(Beneficiary.id == uuid.UUID(body["id"]))
    )
    assert stored is not None
    assert stored.user_id == user.id
    assert stored.account_number == ACCOUNT_NUMBER
    assert not hasattr(stored, "balance")


def test_create_beneficiary_accepts_valid_bank_codes(api, beneficiary_user):
    _, headers = beneficiary_user
    valid_bank_codes = [
        ("058", "058"),
        ("ab-12", "AB-12"),
        ("abc_123", "ABC_123"),
        (" 123456 ", "123456"),
    ]

    for index, (bank_code, expected) in enumerate(valid_bank_codes):
        response = create_beneficiary(
            api,
            headers,
            bank_code=bank_code,
            account_number=f"012345678{index}",
        )

        assert response.status_code == 201
        assert response.json()["bank_code"] == expected


def test_create_beneficiary_rejects_invalid_bank_codes(
    api,
    db_session,
    beneficiary_user,
):
    _, headers = beneficiary_user
    invalid_bank_codes = [
        "",
        "   ",
        "\t058",
        "058\n",
        "\x00",
        "12 34",
        "ABC$",
        "A/B",
        "A" * 33,
    ]

    for index, bank_code in enumerate(invalid_bank_codes):
        response = create_beneficiary(
            api,
            headers,
            bank_code=bank_code,
            account_number=f"012345678{index}",
        )
        assert response.status_code == 422

    assert db_session.scalar(select(func.count()).select_from(Beneficiary)) == 0


def test_list_and_get_beneficiaries(api, beneficiary_user):
    _, headers = beneficiary_user
    first = create_beneficiary(api, headers).json()
    second = create_beneficiary(
        api,
        headers,
        name="Bob",
        bank_name="Zenith Bank",
        bank_code="057",
        account_number="9876543210",
    ).json()

    list_response = api.get("/beneficiaries", headers=headers)

    assert list_response.status_code == 200
    beneficiaries = list_response.json()
    assert {item["id"] for item in beneficiaries} == {first["id"], second["id"]}
    assert all(item["account_number_masked"] for item in beneficiaries)
    assert '"account_number":' not in list_response.text
    assert ACCOUNT_NUMBER not in list_response.text
    assert "9876543210" not in list_response.text

    get_response = api.get(f"/beneficiaries/{first['id']}", headers=headers)

    assert get_response.status_code == 200
    assert get_response.json() == first
    assert ACCOUNT_NUMBER not in get_response.text

    missing_response = api.get(
        f"/beneficiaries/{uuid.uuid4()}",
        headers=headers,
    )
    assert missing_response.status_code == 404
    assert missing_response.json()["error"]["code"] == "beneficiary_not_found"


def test_update_beneficiary(api, db_session, beneficiary_user):
    _, headers = beneficiary_user
    beneficiary = create_beneficiary(api, headers).json()
    beneficiary_id = uuid.UUID(beneficiary["id"])

    response = api.patch(
        f"/beneficiaries/{beneficiary_id}",
        headers=headers,
        json={
            "name": "  Grace  ",
            "bank_name": "  Zenith Bank  ",
            "bank_code": "  057  ",
            "account_number": "9876543210",
        },
    )

    assert response.status_code == 200
    body = response.json()
    assert body["name"] == "Grace"
    assert body["bank_name"] == "Zenith Bank"
    assert body["bank_code"] == "057"
    assert body["account_number_masked"] == "******3210"
    assert "account_number" not in body
    assert "9876543210" not in response.text

    db_session.expire_all()
    stored = db_session.get(Beneficiary, beneficiary_id)
    assert stored is not None
    assert stored.name == "Grace"
    assert stored.account_number == "9876543210"

    partial = api.patch(
        f"/beneficiaries/{beneficiary_id}",
        headers=headers,
        json={"name": "Grace A."},
    )

    assert partial.status_code == 200
    assert partial.json()["name"] == "Grace A."
    assert partial.json()["bank_name"] == "Zenith Bank"
    assert partial.json()["account_number_masked"] == "******3210"


def test_duplicate_active_beneficiary_returns_conflict(
    api,
    db_session,
    beneficiary_user,
):
    _, headers = beneficiary_user
    first = create_beneficiary(api, headers, bank_code="ab-12").json()

    duplicate = create_beneficiary(api, headers, bank_code="AB-12")

    assert duplicate.status_code == 409
    assert duplicate.json()["error"]["code"] == "duplicate_beneficiary"

    other = create_beneficiary(
        api,
        headers,
        name="Bob",
        bank_code="057",
        account_number="9876543210",
    ).json()
    duplicate_update = api.patch(
        f"/beneficiaries/{other['id']}",
        headers=headers,
        json={"bank_code": first["bank_code"], "account_number": ACCOUNT_NUMBER},
    )

    assert duplicate_update.status_code == 409
    assert duplicate_update.json()["error"]["code"] == "duplicate_beneficiary"

    db_session.expire_all()
    stored = db_session.get(Beneficiary, uuid.UUID(other["id"]))
    assert stored is not None
    assert stored.bank_code == "057"
    assert stored.account_number == "9876543210"
    assert db_session.scalar(select(func.count()).select_from(Beneficiary)) == 2


def test_create_beneficiary_after_deactivation(api, db_session, beneficiary_user):
    _, headers = beneficiary_user
    first = create_beneficiary(api, headers).json()
    beneficiary_id = uuid.UUID(first["id"])

    assert (
        api.delete(f"/beneficiaries/{beneficiary_id}", headers=headers).status_code
        == 204
    )

    second = create_beneficiary(api, headers)

    assert second.status_code == 201
    assert second.json()["id"] != first["id"]

    db_session.expire_all()
    assert db_session.scalar(select(func.count()).select_from(Beneficiary)) == 2
    assert (
        db_session.scalar(
            select(func.count())
            .select_from(Beneficiary)
            .where(Beneficiary.is_active.is_(True))
        )
        == 1
    )
    listed = api.get("/beneficiaries", headers=headers).json()
    assert [beneficiary["id"] for beneficiary in listed] == [second.json()["id"]]


def test_deactivate_beneficiary_preserves_record(api, db_session, beneficiary_user):
    _, headers = beneficiary_user
    beneficiary = create_beneficiary(api, headers).json()
    beneficiary_id = uuid.UUID(beneficiary["id"])

    response = api.delete(f"/beneficiaries/{beneficiary_id}", headers=headers)

    assert response.status_code == 204
    assert response.content == b""

    db_session.expire_all()
    stored = db_session.get(Beneficiary, beneficiary_id)
    assert stored is not None
    assert stored.is_active is False
    assert stored.account_number == ACCOUNT_NUMBER

    assert (
        api.get(f"/beneficiaries/{beneficiary_id}", headers=headers).status_code
        == 404
    )
    assert api.get("/beneficiaries", headers=headers).json() == []
    assert (
        api.patch(
            f"/beneficiaries/{beneficiary_id}",
            headers=headers,
            json={"name": "Ignored"},
        ).status_code
        == 404
    )
    assert (
        api.delete(f"/beneficiaries/{beneficiary_id}", headers=headers).status_code
        == 404
    )


def test_cross_user_access_returns_404(api, db_session, beneficiary_user):
    _, owner_headers = beneficiary_user
    _, other_headers = create_beneficiary_user(
        db_session,
        "other.beneficiary.user@example.com",
    )
    beneficiary = create_beneficiary(api, owner_headers).json()
    beneficiary_id = beneficiary["id"]

    assert (
        api.get(f"/beneficiaries/{beneficiary_id}", headers=other_headers).status_code
        == 404
    )
    assert (
        api.patch(
            f"/beneficiaries/{beneficiary_id}",
            headers=other_headers,
            json={"name": "Stolen"},
        ).status_code
        == 404
    )
    assert (
        api.delete(
            f"/beneficiaries/{beneficiary_id}",
            headers=other_headers,
        ).status_code
        == 404
    )
    assert api.get("/beneficiaries", headers=other_headers).json() == []

    owner_response = api.get(
        f"/beneficiaries/{beneficiary_id}",
        headers=owner_headers,
    )
    assert owner_response.status_code == 200
    assert owner_response.json()["name"] == "Alice"
    assert owner_response.json()["account_number_masked"] == ACCOUNT_NUMBER_MASKED


@pytest.mark.parametrize(
    ("method", "path", "payload"),
    [
        (
            "post",
            "/beneficiaries",
            {
                "name": "Alice",
                "bank_name": "GTBank",
                "bank_code": "058",
                "account_number": ACCOUNT_NUMBER,
            },
        ),
        ("get", "/beneficiaries", None),
        ("get", f"/beneficiaries/{uuid.uuid4()}", None),
        ("patch", f"/beneficiaries/{uuid.uuid4()}", {"name": "Updated"}),
        ("delete", f"/beneficiaries/{uuid.uuid4()}", None),
    ],
)
def test_beneficiary_endpoints_require_authentication(client, method, path, payload):
    kwargs = {"json": payload} if payload is not None else {}
    response = client.request(method, path, **kwargs)

    assert response.status_code == 401
    assert response.json()["error"]["code"] == "invalid_authentication"


def test_create_beneficiary_rejects_invalid_inputs(
    api,
    db_session,
    beneficiary_user,
):
    _, headers = beneficiary_user
    invalid_payloads = [
        {
            "bank_name": "GTBank",
            "bank_code": "058",
            "account_number": ACCOUNT_NUMBER,
        },
        {
            "name": "   ",
            "bank_name": "GTBank",
            "bank_code": "058",
            "account_number": ACCOUNT_NUMBER,
        },
        {
            "name": "Alice",
            "bank_name": "   ",
            "bank_code": "058",
            "account_number": ACCOUNT_NUMBER,
        },
        {
            "name": "Alice",
            "bank_name": "GTBank",
            "bank_code": "   ",
            "account_number": ACCOUNT_NUMBER,
        },
        {
            "name": "Alice",
            "bank_name": "GTBank",
            "bank_code": "058",
            "account_number": "12345",
        },
        {
            "name": "Alice",
            "bank_name": "GTBank",
            "bank_code": "058",
            "account_number": "abcdefghij",
        },
        {
            "name": "Alice",
            "bank_name": "GTBank",
            "bank_code": "058",
            "account_number": "01234567890",
        },
        {
            "name": "Alice",
            "bank_name": "GTBank",
            "bank_code": "058",
            "account_number": ACCOUNT_NUMBER,
            "currency": "USD",
        },
        {
            "name": "Alice",
            "bank_name": "GTBank",
            "bank_code": "058",
            "account_number": ACCOUNT_NUMBER,
            "user_id": str(uuid.uuid4()),
        },
        {
            "name": "Alice",
            "bank_name": "GTBank",
            "bank_code": "058",
            "account_number": ACCOUNT_NUMBER,
            "balance": 1000,
        },
    ]

    for payload in invalid_payloads:
        response = api.post("/beneficiaries", json=payload, headers=headers)
        assert response.status_code == 422

    assert db_session.scalar(select(func.count()).select_from(Beneficiary)) == 0


def test_invalid_account_number_is_not_echoed(api, beneficiary_user):
    _, headers = beneficiary_user
    response = create_beneficiary(api, headers, account_number="12345")

    assert response.status_code == 422
    assert "12345" not in response.text


def test_update_beneficiary_rejects_invalid_inputs(
    api,
    db_session,
    beneficiary_user,
):
    _, headers = beneficiary_user
    beneficiary = create_beneficiary(api, headers).json()
    invalid_payloads = [
        {"name": "   "},
        {"name": None},
        {"bank_name": "   "},
        {"bank_name": None},
        {"bank_code": "   "},
        {"bank_code": "12 34"},
        {"bank_code": "\t058"},
        {"bank_code": None},
        {"account_number": "12345"},
        {"account_number": "abcdefghij"},
        {"account_number": None},
        {"currency": "USD"},
        {"currency": None},
        {"user_id": str(uuid.uuid4())},
        {"balance": 1000},
    ]

    for payload in invalid_payloads:
        response = api.patch(
            f"/beneficiaries/{beneficiary['id']}",
            json=payload,
            headers=headers,
        )
        assert response.status_code == 422

    db_session.expire_all()
    stored = db_session.get(Beneficiary, uuid.UUID(beneficiary["id"]))
    assert stored is not None
    assert stored.name == "Alice"
    assert stored.bank_name == "GTBank"
    assert stored.bank_code == "058"
    assert stored.account_number == ACCOUNT_NUMBER
    assert stored.currency == "NGN"


def test_beneficiary_has_no_mutable_balance_field():
    assert "balance" not in Beneficiary.__table__.columns
    assert not hasattr(Beneficiary, "balance")
    assert "balance" not in BeneficiaryResponse.model_fields
    assert "account_number" not in BeneficiaryResponse.model_fields
    assert "account_number_masked" in BeneficiaryResponse.model_fields
