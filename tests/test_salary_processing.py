import uuid
import pytest
from sqlalchemy import func, select

from app.core.security import create_access_token, hash_password
from app.domain.salary import (
    LedgerDirection,
    NormalBalance,
    TransferResultStatus,
)
from app.models.beneficiary_transfer import BeneficiaryTransfer
from app.models.ledger import Journal, LedgerAccount, LedgerEntry
from app.models.salary_account import SalaryAccount
from app.models.split_execution import SplitExecution
from app.models.user import User
from app.providers.salary_accounts import FailingSalaryAccountProvider
from app.providers.transfers import FakeBeneficiaryTransferProvider
from app.services.ledger import wallet_balance

PASSWORD = "correct horse battery staple"


def create_user(db_session, email: str) -> tuple[User, dict[str, str]]:
    user = User(
        email=email,
        password_hash=hash_password(PASSWORD),
        full_name="Salary User",
    )
    db_session.add(user)
    db_session.commit()
    db_session.refresh(user)
    token, _ = create_access_token(user.id)
    return user, {"Authorization": f"Bearer {token}"}


@pytest.fixture
def api(client, db_session, override_database):
    override_database(db_session)
    return client


@pytest.fixture
def salary_user(db_session):
    return create_user(db_session, "salary.user@example.com")


def provision_salary_account(api, headers):
    response = api.post("/salary-accounts", headers=headers)
    assert response.status_code == 201, response.json()
    return response.json()


def create_payment(api, headers, **overrides):
    payload = {
        "provider": "fake",
        "provider_transaction_reference": f"tx-{uuid.uuid4()}",
        "provider_event_id": f"evt-{uuid.uuid4()}",
        "amount": 100_000,
        "currency": "NGN",
        "expected_salary_day": 25,
    }
    payload.update(overrides)
    return api.post("/salary-payments", json=payload, headers=headers)


def create_wallet(api, headers, name="Salary wallet", category="savings"):
    response = api.post(
        "/wallets",
        json={"name": name, "category": category, "currency": "NGN"},
        headers=headers,
    )
    assert response.status_code == 201, response.json()
    return response.json()


def create_beneficiary(api, headers, **overrides):
    payload = {
        "name": "Landlord",
        "bank_name": "Example Bank",
        "bank_code": "058",
        "account_number": "0123456789",
        "currency": "NGN",
    }
    payload.update(overrides)
    response = api.post("/beneficiaries", json=payload, headers=headers)
    assert response.status_code == 201, response.json()
    return response.json()


def create_rule(api, headers, **payload):
    response = api.post("/split-rules", json=payload, headers=headers)
    assert response.status_code == 201, response.json()
    return response.json()


def confirm_payment(api, headers, payment_id):
    return api.post(f"/salary-payments/{payment_id}/confirm", headers=headers)


def test_provision_salary_account_and_retrieve(salary_user, api):
    _, headers = salary_user

    assert api.get("/salary-accounts", headers=headers).status_code == 404

    body = provision_salary_account(api, headers)
    assert body["provider"] == "fake"
    assert body["account_number"].isdigit()
    assert body["status"] == "active"
    assert body["currency"] == "NGN"

    assert api.get("/salary-accounts", headers=headers).json() == body
    assert api.get("/salary-accounts/me", headers=headers).json() == body

    duplicate = api.post("/salary-accounts", headers=headers)
    assert duplicate.status_code == 409
    assert duplicate.json()["error"]["code"] == "salary_account_exists"


def test_salary_account_provisioning_failure(client, db_session, override_database):
    override_database(db_session)
    _, headers = create_user(db_session, "salary.fail@example.com")
    from app.providers.salary_accounts import get_salary_account_provider

    client.app.dependency_overrides[get_salary_account_provider] = (
        FailingSalaryAccountProvider
    )
    response = client.post("/salary-accounts", headers=headers)

    assert response.status_code == 502
    assert response.json()["error"]["code"] == "salary_account_provisioning_failed"
    assert db_session.scalar(select(func.count()).select_from(SalaryAccount)) == 0


def test_create_and_confirm_payment_without_rules(api, db_session, salary_user):
    user, headers = salary_user
    provision_salary_account(api, headers)

    response = create_payment(api, headers)
    assert response.status_code == 201, response.json()
    payment = response.json()
    assert payment["status"] == "pending"
    assert payment["amount"] == 100_000

    duplicate = create_payment(
        api,
        headers,
        provider_transaction_reference=payment[
            "provider_transaction_reference"
        ],
    )
    assert duplicate.status_code == 409
    assert duplicate.json()["error"]["code"] == "duplicate_salary_payment"

    confirmed = confirm_payment(api, headers, payment["id"])
    assert confirmed.status_code == 200, confirmed.json()
    body = confirmed.json()
    assert body["payment"]["status"] == "confirmed"
    assert body["payment"]["confirmed_at"]
    assert body["execution"]["status"] == "completed"
    assert body["execution"]["allocated_total"] == 0
    assert body["execution"]["remainder_amount"] == 100_000

    journal = db_session.scalar(select(Journal))
    assert journal is not None
    assert journal.total_debit == journal.total_credit == 100_000
    assert journal.reference_type == "salary_payment"

    repeated = confirm_payment(api, headers, payment["id"])
    assert repeated.status_code == 200
    assert (
        db_session.scalar(
            select(func.count()).select_from(SplitExecution)
        )
        == 1
    )
    assert (
        db_session.scalar(select(func.count()).select_from(Journal))
        == 1
    )


def test_automatic_wallet_split_uses_priority_and_original_amount(
    api,
    db_session,
    salary_user,
):
    user, headers = salary_user
    provision_salary_account(api, headers)
    rent = create_wallet(api, headers, "Rent", "bills")
    food = create_wallet(api, headers, "Food", "food")
    food_rule = create_rule(
        api,
        headers,
        wallet_id=food["id"],
        allocation_type="fixed",
        fixed_amount=20_000,
        priority=2,
    )
    create_rule(
        api,
        headers,
        wallet_id=rent["id"],
        allocation_type="percentage",
        percentage="50.00",
        priority=1,
    )
    payment = create_payment(api, headers).json()

    confirmed = confirm_payment(api, headers, payment["id"])
    assert confirmed.status_code == 200, confirmed.json()
    execution = confirmed.json()["execution"]
    assert execution["status"] == "completed"
    assert execution["proposed_total"] == 70_000
    assert execution["allocated_total"] == 70_000
    assert execution["remainder_amount"] == 30_000
    assert [item["rule_priority"] for item in execution["allocations"]] == [
        1,
        2,
    ]
    assert execution["allocations"][0]["actual_amount"] == 50_000
    assert execution["allocations"][1]["actual_amount"] == 20_000

    assert wallet_balance(db_session, uuid.UUID(rent["id"]), "NGN") == 50_000
    assert wallet_balance(db_session, uuid.UUID(food["id"]), "NGN") == 20_000
    assert wallet_balance(
        db_session,
        uuid.UUID(rent["id"]),
        "NGN",
    ) + wallet_balance(db_session, uuid.UUID(food["id"]), "NGN") == 70_000

    assert (
        api.delete(f"/split-rules/{food_rule['id']}", headers=headers).status_code
        == 204
    )
    history = api.get(
        f"/salary-payments/{payment['id']}/split-executions",
        headers=headers,
    )
    assert history.status_code == 200
    assert history.json()[0]["allocations"][1]["rule_priority"] == 2
    assert history.json()[0]["allocations"][1]["actual_amount"] == 20_000


def _ledger_balance(db_session, code: str) -> int:
    account = db_session.scalar(
        select(LedgerAccount).where(LedgerAccount.code == code)
    )
    if account is None:
        return 0
    totals = dict(
        db_session.execute(
            select(LedgerEntry.direction, func.sum(LedgerEntry.amount))
            .where(LedgerEntry.ledger_account_id == account.id)
            .group_by(LedgerEntry.direction)
        ).all()
    )
    debit = int(totals.get(LedgerDirection.DEBIT.value, 0) or 0)
    credit = int(totals.get(LedgerDirection.CREDIT.value, 0) or 0)
    if account.normal_balance == NormalBalance.DEBIT.value:
        return debit - credit
    return credit - debit


def _assert_all_journals_balanced(db_session):
    journals = db_session.scalars(select(Journal)).all()
    for journal in journals:
        assert journal.total_debit == journal.total_credit
        totals = dict(
            db_session.execute(
                select(
                    LedgerEntry.direction,
                    func.sum(LedgerEntry.amount),
                )
                .where(LedgerEntry.journal_id == journal.id)
                .group_by(LedgerEntry.direction)
            ).all()
        )
        assert int(totals.get("debit", 0)) == int(totals.get("credit", 0))


def test_fixed_insufficient_and_percentage_cap(api, db_session, salary_user):
    _, headers = salary_user
    provision_salary_account(api, headers)
    fixed_wallet = create_wallet(api, headers, "Fixed", "bills")
    percent_wallet = create_wallet(api, headers, "Percent", "food")
    create_rule(
        api,
        headers,
        wallet_id=fixed_wallet["id"],
        allocation_type="fixed",
        fixed_amount=60_000,
        priority=1,
    )
    create_rule(
        api,
        headers,
        wallet_id=percent_wallet["id"],
        allocation_type="percentage",
        percentage="50.00",
        priority=2,
    )
    payment = create_payment(api, headers, amount=50_000).json()

    confirmed = confirm_payment(api, headers, payment["id"])
    assert confirmed.status_code == 200, confirmed.json()
    execution = confirmed.json()["execution"]

    assert execution["status"] == "partially_completed"
    assert execution["proposed_total"] == 85_000
    assert execution["allocated_total"] == 25_000
    assert execution["remainder_amount"] == 25_000
    assert execution["allocations"][0]["actual_amount"] == 0
    assert execution["allocations"][0]["status"] == "skipped"
    assert "Insufficient funds" in execution["allocations"][0]["failure_reason"]
    assert execution["allocations"][1]["actual_amount"] == 25_000
    assert wallet_balance(
        db_session, uuid.UUID(fixed_wallet["id"]), "NGN"
    ) == 0
    assert wallet_balance(
        db_session, uuid.UUID(percent_wallet["id"]), "NGN"
    ) == 25_000
    _assert_all_journals_balanced(db_session)

    wallets_response = api.get("/wallets", headers=headers)
    assert wallets_response.status_code == 200
    balances = {
        item["id"]: item["balance"] for item in wallets_response.json()
    }
    assert balances[fixed_wallet["id"]] == 0
    assert balances[percent_wallet["id"]] == 25_000


def test_successful_beneficiary_transfer_settles_clearing_account(
    api,
    db_session,
    salary_user,
):
    _, headers = salary_user
    provision_salary_account(api, headers)
    beneficiary = create_beneficiary(api, headers)
    create_rule(
        api,
        headers,
        beneficiary_id=beneficiary["id"],
        allocation_type="percentage",
        percentage="100.00",
        priority=1,
    )
    payment = create_payment(api, headers).json()

    confirmed = confirm_payment(api, headers, payment["id"])
    assert confirmed.status_code == 200, confirmed.json()
    execution = confirmed.json()["execution"]
    assert execution["status"] == "completed"
    assert execution["allocated_total"] == 100_000
    assert execution["remainder_amount"] == 0

    allocation = execution["allocations"][0]
    assert allocation["status"] == "succeeded"
    assert allocation["destination_account_number_masked"] == "******6789"
    assert allocation["destination_name"] == beneficiary["name"]

    transfer = db_session.scalar(select(BeneficiaryTransfer))
    assert transfer is not None
    assert transfer.status == "succeeded"
    assert transfer.provider_reference

    salary_account = db_session.scalar(select(SalaryAccount))
    assert _ledger_balance(
        db_session, f"salary:{salary_account.id}:NGN"
    ) == 0
    assert _ledger_balance(
        db_session, f"beneficiary:{uuid.UUID(beneficiary['id'])}:NGN"
    ) == 0
    assert _ledger_balance(db_session, "system:salary_receipts:NGN") == 0
    _assert_all_journals_balanced(db_session)


def test_failed_beneficiary_transfer_releases_reserved_funds(
    api,
    db_session,
    salary_user,
):
    _, headers = salary_user
    provision_salary_account(api, headers)
    beneficiary = create_beneficiary(api, headers)
    create_rule(
        api,
        headers,
        beneficiary_id=beneficiary["id"],
        allocation_type="percentage",
        percentage="100.00",
        priority=1,
    )
    payment = create_payment(api, headers).json()

    from app.providers.transfers import get_beneficiary_transfer_provider

    api.app.dependency_overrides[get_beneficiary_transfer_provider] = (
        lambda: FakeBeneficiaryTransferProvider(
            [TransferResultStatus.FAILED]
        )
    )
    confirmed = confirm_payment(api, headers, payment["id"])
    assert confirmed.status_code == 200, confirmed.json()
    execution = confirmed.json()["execution"]
    assert execution["status"] == "failed"
    assert execution["allocated_total"] == 0
    assert execution["remainder_amount"] == 100_000
    allocation = execution["allocations"][0]
    assert allocation["status"] == "failed"
    assert allocation["actual_amount"] == 0

    transfer = db_session.scalar(select(BeneficiaryTransfer))
    assert transfer.status == "failed"
    salary_account = db_session.scalar(select(SalaryAccount))
    assert _ledger_balance(
        db_session, f"salary:{salary_account.id}:NGN"
    ) == 100_000
    assert _ledger_balance(
        db_session, f"beneficiary:{uuid.UUID(beneficiary['id'])}:NGN"
    ) == 0
    _assert_all_journals_balanced(db_session)


def test_uncertain_transfer_reconciliation_success_and_failure(
    api,
    db_session,
    salary_user,
):
    _, headers = salary_user
    provision_salary_account(api, headers)
    beneficiary = create_beneficiary(api, headers)
    create_rule(
        api,
        headers,
        beneficiary_id=beneficiary["id"],
        allocation_type="percentage",
        percentage="100.00",
        priority=1,
    )

    from app.providers.transfers import get_beneficiary_transfer_provider

    first_payment = create_payment(api, headers, amount=60_000).json()
    api.app.dependency_overrides[get_beneficiary_transfer_provider] = (
        lambda: FakeBeneficiaryTransferProvider(
            [TransferResultStatus.UNCERTAIN]
        )
    )
    first = confirm_payment(api, headers, first_payment["id"])
    assert first.status_code == 200, first.json()
    first_execution = first.json()["execution"]
    assert first_execution["status"] == "partially_completed"
    assert first_execution["allocations"][0]["status"] == "uncertain"
    assert first_execution["allocations"][0]["actual_amount"] == 60_000

    api.app.dependency_overrides[get_beneficiary_transfer_provider] = (
        lambda: FakeBeneficiaryTransferProvider(
            [TransferResultStatus.SUCCEEDED]
        )
    )
    reconciled = api.post(
        "/beneficiary-transfers/reconcile",
        headers=headers,
    )
    assert reconciled.status_code == 200, reconciled.json()
    assert reconciled.json() == {
        "checked": 1,
        "succeeded": 1,
        "failed": 0,
        "uncertain": 0,
    }
    salary_account = db_session.scalar(select(SalaryAccount))
    assert _ledger_balance(
        db_session, f"salary:{salary_account.id}:NGN"
    ) == 0

    second_payment = create_payment(api, headers, amount=40_000).json()
    api.app.dependency_overrides[get_beneficiary_transfer_provider] = (
        lambda: FakeBeneficiaryTransferProvider(
            [TransferResultStatus.UNCERTAIN]
        )
    )
    second = confirm_payment(api, headers, second_payment["id"])
    assert second.status_code == 200, second.json()

    api.app.dependency_overrides[get_beneficiary_transfer_provider] = (
        lambda: FakeBeneficiaryTransferProvider(
            [TransferResultStatus.FAILED]
        )
    )
    reconciled = api.post(
        "/beneficiary-transfers/reconcile",
        headers=headers,
    )
    assert reconciled.status_code == 200, reconciled.json()
    assert reconciled.json() == {
        "checked": 1,
        "succeeded": 0,
        "failed": 1,
        "uncertain": 0,
    }
    assert _ledger_balance(
        db_session, f"salary:{salary_account.id}:NGN"
    ) == 40_000
    _assert_all_journals_balanced(db_session)


def test_manual_preview_execution_and_idempotency(
    api,
    db_session,
    salary_user,
):
    _, headers = salary_user
    provision_salary_account(api, headers)
    wallet = create_wallet(api, headers)
    create_rule(
        api,
        headers,
        wallet_id=wallet["id"],
        allocation_type="percentage",
        percentage="40.00",
        priority=1,
    )
    payment = create_payment(api, headers).json()
    confirmed = confirm_payment(api, headers, payment["id"])
    assert confirmed.status_code == 200, confirmed.json()
    assert wallet_balance(db_session, uuid.UUID(wallet["id"]), "NGN") == 40_000

    execution_count = db_session.scalar(
        select(func.count()).select_from(SplitExecution)
    )
    journal_count = db_session.scalar(
        select(func.count()).select_from(Journal)
    )
    preview = api.get(
        f"/salary-payments/{payment['id']}/split-preview",
        headers=headers,
    )
    assert preview.status_code == 200, preview.json()
    preview_body = preview.json()
    assert preview_body["available_amount"] == 60_000
    assert preview_body["proposed_total"] == 40_000
    assert preview_body["planned_total"] == 40_000
    assert preview_body["remainder_amount"] == 20_000
    assert preview_body["allocations"][0]["planned_amount"] == 40_000
    assert (
        db_session.scalar(select(func.count()).select_from(SplitExecution))
        == execution_count
    )
    assert (
        db_session.scalar(select(func.count()).select_from(Journal))
        == journal_count
    )

    first = api.post(
        f"/salary-payments/{payment['id']}/split-executions",
        json={"idempotency_key": "manual-key-1"},
        headers=headers,
    )
    assert first.status_code == 201, first.json()
    first_body = first.json()
    assert first_body["trigger_type"] == "manual"
    assert first_body["status"] == "completed"
    assert first_body["allocated_total"] == 40_000
    assert first_body["remainder_amount"] == 20_000
    assert wallet_balance(db_session, uuid.UUID(wallet["id"]), "NGN") == 80_000

    repeated = api.post(
        f"/salary-payments/{payment['id']}/split-executions",
        json={"idempotency_key": "manual-key-1"},
        headers=headers,
    )
    assert repeated.status_code == 201
    assert repeated.json()["id"] == first_body["id"]
    assert wallet_balance(db_session, uuid.UUID(wallet["id"]), "NGN") == 80_000
    assert (
        db_session.scalar(select(func.count()).select_from(SplitExecution))
        == 2
    )


def test_inactive_destination_is_skipped_without_side_effects(
    api,
    db_session,
    salary_user,
):
    _, headers = salary_user
    provision_salary_account(api, headers)
    wallet = create_wallet(api, headers)
    create_rule(
        api,
        headers,
        wallet_id=wallet["id"],
        allocation_type="percentage",
        percentage="100.00",
        priority=1,
    )
    assert api.delete(f"/wallets/{wallet['id']}", headers=headers).status_code == 204
    payment = create_payment(api, headers).json()

    confirmed = confirm_payment(api, headers, payment["id"])
    assert confirmed.status_code == 200, confirmed.json()
    execution = confirmed.json()["execution"]
    assert execution["status"] == "failed"
    assert execution["allocated_total"] == 0
    assert execution["remainder_amount"] == 100_000
    assert execution["allocations"][0]["status"] == "skipped"
    assert "inactive" in execution["allocations"][0]["failure_reason"]
    assert wallet_balance(db_session, uuid.UUID(wallet["id"]), "NGN") == 0

    count = db_session.scalar(
        select(func.count()).select_from(SplitExecution)
    )
    preview = api.get(
        f"/salary-payments/{payment['id']}/split-preview",
        headers=headers,
    )
    assert preview.status_code == 200
    assert preview.json()["planned_total"] == 0
    assert (
        db_session.scalar(select(func.count()).select_from(SplitExecution))
        == count
    )


def test_salary_processing_validation_and_ownership(
    api,
    db_session,
    salary_user,
):
    user, headers = salary_user
    other_user, other_headers = create_user(
        db_session,
        "other.salary@example.com",
    )

    for method, path in (
        ("post", "/salary-accounts"),
        ("get", "/salary-accounts"),
        ("post", "/salary-payments"),
        ("get", "/salary-payments"),
        ("get", "/split-executions"),
        ("post", "/beneficiary-transfers/reconcile"),
    ):
        response = api.request(method, path, headers={})
        assert response.status_code == 401

    missing = create_payment(api, headers)
    assert missing.status_code == 422
    assert missing.json()["error"]["code"] == "invalid_salary_payment"

    provision_salary_account(api, headers)
    mismatch = create_payment(api, headers, provider="other")
    assert mismatch.status_code == 422
    assert mismatch.json()["error"]["code"] == "invalid_salary_payment"

    invalid = create_payment(api, headers, amount=0, currency="USD")
    assert invalid.status_code == 422

    payment = create_payment(api, headers).json()
    same_event = create_payment(
        api,
        headers,
        provider_event_id=payment["provider_event_id"],
    )
    assert same_event.status_code == 409

    assert (
        api.get(
            f"/salary-payments/{payment['id']}",
            headers=other_headers,
        ).status_code
        == 404
    )
    assert (
        api.get(
            f"/salary-payments/{payment['id']}/split-preview",
            headers=other_headers,
        ).status_code
        == 404
    )
    assert (
        api.post(
            f"/salary-payments/{payment['id']}/confirm",
            headers=other_headers,
        ).status_code
        == 404
    )

    pending_preview = api.get(
        f"/salary-payments/{payment['id']}/split-preview",
        headers=headers,
    )
    assert pending_preview.status_code == 422
    assert (
        pending_preview.json()["error"]["code"]
        == "invalid_split_execution"
    )

    assert api.get("/split-executions", headers=headers).json() == []
