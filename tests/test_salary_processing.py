import os
import uuid
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from app.domain.salary import (
    LedgerDirection,
    NormalBalance,
    SalaryPaymentStatus,
    TransferResultStatus,
)
from app.models.beneficiary_transfer import BeneficiaryTransfer
from app.models.ledger import Journal, LedgerAccount, LedgerEntry
from app.models.salary_account import SalaryAccount
from app.models.salary_payment import SalaryPayment
from app.models.split_execution import SplitExecution
from app.models.user import User
from app.providers.salary_accounts import (
    FailingSalaryAccountProvider,
    FakeSalaryAccountProvider,
)
from app.providers.transfers import FakeBeneficiaryTransferProvider
from app.schemas.salary_payments import SalaryPaymentCreate
from app.services.ledger import wallet_balance
from app.services.salary_accounts import (
    provision_salary_account as provision_salary_account_service,
)
from app.services.salary_payments import create_salary_payment
from app.services.split_executions import execute_manual
from tests.factories import create_user

PROVIDER_HEADERS = {
    "X-PaySplit-Provider-Token": os.environ[
        "SALARY_PAYMENT_SIMULATION_TOKEN"
    ]
}


@pytest.fixture
def salary_user(db_session):
    return create_user(
        db_session,
        "salary.user@example.com",
        "Salary User",
    )


def provision_salary_account(api, headers):
    response = api.post("/salary-accounts", headers=headers)
    assert response.status_code == 201, response.json()
    return response.json()


def create_payment(api, headers, **overrides):
    account_response = api.get("/salary-accounts", headers=headers)
    payload = {
        "provider": "fake",
        "salary_account_number": (
            account_response.json()["account_number"]
            if account_response.status_code == 200
            else "0000000000"
        ),
        "provider_transaction_reference": f"tx-{uuid.uuid4()}",
        "provider_event_id": f"evt-{uuid.uuid4()}",
        "amount": 100_000,
        "currency": "NGN",
        "expected_salary_day": 25,
    }
    payload.update(overrides)
    return api.post(
        "/provider/salary-payments/events",
        json=payload,
        headers=PROVIDER_HEADERS,
    )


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
    assert duplicate.status_code == 200
    assert duplicate.json()["id"] == body["id"]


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


def test_verified_provider_event_confirms_payment_without_rules(
    api,
    db_session,
    salary_user,
):
    _, headers = salary_user
    provision_salary_account(api, headers)

    response = create_payment(api, headers)
    assert response.status_code == 200, response.json()
    body = response.json()
    payment = body["payment"]
    assert payment["status"] == "confirmed"
    assert payment["confirmed_at"]
    assert payment["amount"] == 100_000
    assert body["execution"]["status"] == "completed"
    assert body["execution"]["allocated_total"] == 0
    assert body["execution"]["remainder_amount"] == 100_000

    journal = db_session.scalar(select(Journal))
    assert journal is not None
    assert journal.total_debit == journal.total_credit == 100_000
    assert journal.reference_type == "salary_payment"

    duplicate = create_payment(
        api,
        headers,
        provider_transaction_reference=payment[
            "provider_transaction_reference"
        ],
        provider_event_id=payment["provider_event_id"],
    )
    assert duplicate.status_code == 200, duplicate.json()
    assert duplicate.json()["payment"]["id"] == payment["id"]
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


def test_provider_transaction_replay_with_new_event_id_is_rejected(
    api,
    db_session,
    salary_user,
):
    _, headers = salary_user
    provision_salary_account(api, headers)

    first = create_payment(api, headers)
    assert first.status_code == 200, first.json()
    payment = first.json()["payment"]

    replay = create_payment(
        api,
        headers,
        provider_transaction_reference=payment[
            "provider_transaction_reference"
        ],
        provider_event_id=f"replay-{uuid.uuid4()}",
    )

    assert replay.status_code == 409
    assert replay.json()["error"]["code"] == "salary_payment_event_conflict"
    assert (
        db_session.scalar(select(func.count()).select_from(SalaryPayment))
        == 1
    )
    assert (
        db_session.scalar(select(func.count()).select_from(Journal))
        == 1
    )
    assert (
        db_session.scalar(select(func.count()).select_from(SplitExecution))
        == 1
    )


def test_provider_event_cannot_confirm_failed_payment(
    api,
    db_session,
    salary_user,
):
    user, headers = salary_user
    provision_salary_account(api, headers)
    account = api.get("/salary-accounts", headers=headers).json()

    payment = create_salary_payment(
        db_session,
        user.id,
        SalaryPaymentCreate(
            provider="fake",
            provider_transaction_reference=f"tx-pending-{uuid.uuid4()}",
            provider_event_id=f"evt-pending-{uuid.uuid4()}",
            amount=100_000,
            currency="NGN",
            expected_salary_day=25,
        ),
    )
    payment.status = SalaryPaymentStatus.FAILED.value
    db_session.commit()

    response = api.post(
        "/provider/salary-payments/events",
        json={
            "provider": "fake",
            "salary_account_number": account["account_number"],
            "provider_transaction_reference": (
                payment.provider_transaction_reference
            ),
            "provider_event_id": payment.provider_event_id,
            "amount": payment.amount,
            "currency": payment.currency,
            "expected_salary_day": payment.expected_salary_day,
        },
        headers={
            "X-PaySplit-Provider-Token": os.environ[
                "SALARY_PAYMENT_SIMULATION_TOKEN"
            ]
        },
    )

    assert response.status_code == 409
    assert response.json()["error"]["code"] == "invalid_salary_payment_transition"
    assert (
        db_session.scalar(select(func.count()).select_from(Journal))
        == 0
    )
    assert (
        db_session.scalar(select(func.count()).select_from(SplitExecution))
        == 0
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
    response = create_payment(api, headers)
    assert response.status_code == 200, response.json()
    body = response.json()
    payment = body["payment"]
    execution = body["execution"]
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
    response = create_payment(api, headers, amount=50_000)
    assert response.status_code == 200, response.json()
    execution = response.json()["execution"]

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
    response = create_payment(api, headers)
    assert response.status_code == 200, response.json()
    execution = response.json()["execution"]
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
    from app.providers.transfers import get_beneficiary_transfer_provider

    api.app.dependency_overrides[get_beneficiary_transfer_provider] = (
        lambda: FakeBeneficiaryTransferProvider(
            [TransferResultStatus.FAILED]
        )
    )
    response = create_payment(api, headers)
    assert response.status_code == 200, response.json()
    execution = response.json()["execution"]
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

    api.app.dependency_overrides[get_beneficiary_transfer_provider] = (
        lambda: FakeBeneficiaryTransferProvider(
            [TransferResultStatus.UNCERTAIN]
        )
    )
    first = create_payment(api, headers, amount=60_000)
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

    api.app.dependency_overrides[get_beneficiary_transfer_provider] = (
        lambda: FakeBeneficiaryTransferProvider(
            [TransferResultStatus.UNCERTAIN]
        )
    )
    second = create_payment(api, headers, amount=40_000)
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
    response = create_payment(api, headers)
    assert response.status_code == 200, response.json()
    payment = response.json()["payment"]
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
    response = create_payment(api, headers)
    assert response.status_code == 200, response.json()
    payment = response.json()["payment"]
    execution = response.json()["execution"]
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
        ("get", "/salary-payments"),
        ("get", "/split-executions"),
        ("post", "/beneficiary-transfers/reconcile"),
    ):
        response = api.request(method, path, headers={})
        assert response.status_code == 401

    missing = create_payment(api, headers)
    assert missing.status_code == 422
    assert missing.json()["error"]["code"] == "invalid_salary_payment_event"

    provision_salary_account(api, headers)
    mismatch = create_payment(api, headers, provider="other")
    assert mismatch.status_code == 422
    assert mismatch.json()["error"]["code"] == "invalid_salary_payment_event"

    invalid = create_payment(api, headers, amount=0, currency="USD")
    assert invalid.status_code == 422

    payment = create_payment(api, headers).json()["payment"]
    same_event = create_payment(
        api,
        headers,
        provider_event_id=payment["provider_event_id"],
    )
    assert same_event.status_code == 409
    assert (
        same_event.json()["error"]["code"]
        == "salary_payment_event_conflict"
    )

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
            f"/salary-payments/{payment['id']}/split-executions",
            json={"idempotency_key": "other-user-key"},
            headers=other_headers,
        ).status_code
        == 404
    )

    pending = create_salary_payment(
        db_session,
        user.id,
        SalaryPaymentCreate(
            provider="fake",
            provider_transaction_reference=f"tx-pending-{uuid.uuid4()}",
            provider_event_id=f"evt-pending-{uuid.uuid4()}",
            amount=1_000,
            currency="NGN",
            expected_salary_day=25,
        ),
    )
    pending_preview = api.get(
        f"/salary-payments/{pending.id}/split-preview",
        headers=headers,
    )
    assert pending_preview.status_code == 422
    assert (
        pending_preview.json()["error"]["code"]
        == "invalid_split_execution"
    )

    executions = api.get("/split-executions", headers=headers).json()
    assert len(executions) == 1
    assert executions[0]["salary_payment_id"] == payment["id"]


def _session_factory(db_session: Session):
    return sessionmaker(
        bind=db_session.get_bind(),
        autocommit=False,
        autoflush=False,
        expire_on_commit=False,
        class_=Session,
    )


def test_user_cannot_create_or_confirm_salary_payments(
    api,
    db_session,
    salary_user,
):
    _, headers = salary_user
    provision_salary_account(api, headers)

    fabricated = api.post(
        "/salary-payments",
        json={
            "provider": "fake",
            "provider_transaction_reference": f"tx-{uuid.uuid4()}",
            "provider_event_id": f"evt-{uuid.uuid4()}",
            "amount": 1_000_000,
            "currency": "NGN",
            "expected_salary_day": 25,
        },
        headers=headers,
    )
    assert fabricated.status_code in {404, 405}
    assert (
        db_session.scalar(select(func.count()).select_from(Journal))
        == 0
    )

    payment = create_payment(api, headers).json()["payment"]
    journal_count = db_session.scalar(
        select(func.count()).select_from(Journal)
    )
    execution_count = db_session.scalar(
        select(func.count()).select_from(SplitExecution)
    )

    untrusted_confirmation = api.post(
        f"/salary-payments/{payment['id']}/confirm",
        headers=headers,
    )
    assert untrusted_confirmation.status_code in {404, 405}
    assert (
        db_session.scalar(select(func.count()).select_from(Journal))
        == journal_count
    )
    assert (
        db_session.scalar(
            select(func.count()).select_from(SplitExecution)
        )
        == execution_count
    )


def test_untrusted_provider_event_cannot_post_or_split(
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
    account = api.get("/salary-accounts", headers=headers).json()
    payload = {
        "provider": "fake",
        "salary_account_number": account["account_number"],
        "provider_transaction_reference": f"tx-{uuid.uuid4()}",
        "provider_event_id": f"evt-{uuid.uuid4()}",
        "amount": 100_000,
        "currency": "NGN",
        "expected_salary_day": 25,
    }

    missing_token = api.post(
        "/provider/salary-payments/events",
        json=payload,
        headers=headers,
    )
    assert missing_token.status_code == 401
    assert (
        missing_token.json()["error"]["code"]
        == "invalid_provider_event_signature"
    )

    invalid_token = api.post(
        "/provider/salary-payments/events",
        json=payload,
        headers={"X-PaySplit-Provider-Token": "not-the-token"},
    )
    assert invalid_token.status_code == 401

    assert (
        db_session.scalar(select(func.count()).select_from(Journal))
        == 0
    )
    assert (
        db_session.scalar(
            select(func.count()).select_from(SplitExecution)
        )
        == 0
    )
    assert wallet_balance(db_session, uuid.UUID(wallet["id"]), "NGN") == 0


def test_manual_idempotency_key_conflicts_with_another_payment(
    api,
    db_session,
    salary_user,
):
    _, headers = salary_user
    provision_salary_account(api, headers)
    first_payment = create_payment(api, headers).json()["payment"]
    second_payment = create_payment(api, headers).json()["payment"]

    wallet = create_wallet(api, headers)
    create_rule(
        api,
        headers,
        wallet_id=wallet["id"],
        allocation_type="percentage",
        percentage="50.00",
        priority=1,
    )

    first = api.post(
        f"/salary-payments/{first_payment['id']}/split-executions",
        json={"idempotency_key": "shared-key"},
        headers=headers,
    )
    assert first.status_code == 201, first.json()
    first_id = first.json()["id"]
    first_balance = wallet_balance(
        db_session,
        uuid.UUID(wallet["id"]),
        "NGN",
    )
    assert first_balance == 50_000

    repeated = api.post(
        f"/salary-payments/{first_payment['id']}/split-executions",
        json={"idempotency_key": "shared-key"},
        headers=headers,
    )
    assert repeated.status_code == 201
    assert repeated.json()["id"] == first_id

    conflict = api.post(
        f"/salary-payments/{second_payment['id']}/split-executions",
        json={"idempotency_key": "shared-key"},
        headers=headers,
    )
    assert conflict.status_code == 409
    assert conflict.json()["error"]["code"] == "idempotency_key_conflict"
    assert (
        wallet_balance(db_session, uuid.UUID(wallet["id"]), "NGN")
        == first_balance
    )


def test_concurrent_manual_execution_same_key_is_idempotent(
    api,
    db_session,
    salary_user,
):
    user, headers = salary_user
    provision_salary_account(api, headers)
    payment = create_payment(api, headers).json()["payment"]

    wallet = create_wallet(api, headers)
    create_rule(
        api,
        headers,
        wallet_id=wallet["id"],
        allocation_type="percentage",
        percentage="50.00",
        priority=1,
    )

    factory = _session_factory(db_session)
    barrier = Barrier(2)

    def run_manual() -> uuid.UUID:
        session = factory()
        try:
            barrier.wait()
            execution = execute_manual(
                session,
                user.id,
                uuid.UUID(payment["id"]),
                "concurrent-key",
                FakeBeneficiaryTransferProvider(),
            )
            return execution.id
        finally:
            session.close()

    with ThreadPoolExecutor(max_workers=2) as executor:
        futures = [executor.submit(run_manual) for _ in range(2)]
        execution_ids = [future.result() for future in futures]

    assert len(set(execution_ids)) == 1
    assert wallet_balance(db_session, uuid.UUID(wallet["id"]), "NGN") == 50_000
    manual_count = db_session.scalar(
        select(func.count())
        .select_from(SplitExecution)
        .where(
            SplitExecution.salary_payment_id == uuid.UUID(payment["id"]),
            SplitExecution.trigger_type == "manual",
        )
    )
    assert manual_count == 1


def test_different_users_can_provision_accounts(api, db_session):
    _, first_headers = create_user(db_session, "provision.one@example.com")
    _, second_headers = create_user(db_session, "provision.two@example.com")

    first = provision_salary_account(api, first_headers)
    second = provision_salary_account(api, second_headers)

    assert first["id"] != second["id"]
    assert first["status"] == second["status"] == "active"
    assert (
        db_session.scalar(select(func.count()).select_from(SalaryAccount))
        == 2
    )


def _run_provisioning(
    factory,
    user_id: uuid.UUID,
    barrier: Barrier,
) -> tuple[uuid.UUID, bool]:
    session = factory()
    try:
        barrier.wait()
        user = session.get(User, user_id)
        assert user is not None
        account, created = provision_salary_account_service(
            session,
            user,
            FakeSalaryAccountProvider(),
        )
        return account.id, created
    finally:
        session.close()


def test_concurrent_provisioning_for_different_users_does_not_collide(
    db_session,
):
    first_user, _ = create_user(db_session, "concurrent.one@example.com")
    second_user, _ = create_user(db_session, "concurrent.two@example.com")
    factory = _session_factory(db_session)
    barrier = Barrier(2)

    with ThreadPoolExecutor(max_workers=2) as executor:
        futures = [
            executor.submit(
                _run_provisioning,
                factory,
                first_user.id,
                barrier,
            ),
            executor.submit(
                _run_provisioning,
                factory,
                second_user.id,
                barrier,
            ),
        ]
        results = [future.result() for future in futures]

    assert len({account_id for account_id, _ in results}) == 2
    assert all(created for _, created in results)
    assert (
        db_session.scalar(select(func.count()).select_from(SalaryAccount))
        == 2
    )


def test_concurrent_provisioning_for_same_user_is_idempotent(db_session):
    user, _ = create_user(db_session, "concurrent.same@example.com")
    factory = _session_factory(db_session)
    barrier = Barrier(2)

    with ThreadPoolExecutor(max_workers=2) as executor:
        futures = [
            executor.submit(_run_provisioning, factory, user.id, barrier)
            for _ in range(2)
        ]
        results = [future.result() for future in futures]

    assert len({account_id for account_id, _ in results}) == 1
    assert sum(1 for _, created in results if created) == 1
    assert (
        db_session.scalar(select(func.count()).select_from(SalaryAccount))
        == 1
    )
