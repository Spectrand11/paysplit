import secrets
from dataclasses import dataclass
from typing import Protocol

from app.schemas.salary_payments import SalaryPaymentProviderEvent


class SalaryPaymentEventVerificationError(Exception):
    pass


@dataclass(frozen=True)
class VerifiedSalaryPaymentEvent:
    provider: str
    salary_account_number: str
    provider_transaction_reference: str
    provider_event_id: str
    amount: int
    currency: str
    expected_salary_day: int | None


class SalaryPaymentEventVerifier(Protocol):
    def verify(
        self,
        token: str | None,
        event: SalaryPaymentProviderEvent,
    ) -> VerifiedSalaryPaymentEvent:
        ...


class DevelopmentSalaryPaymentEventVerifier:
    """Synthetic verifier for development and tests only.

    This validates a shared token, not a real payment-provider signature.
    It must never be used as production provider verification.
    """

    def __init__(self, expected_token: str) -> None:
        self._expected_token = expected_token

    def verify(
        self,
        token: str | None,
        event: SalaryPaymentProviderEvent,
    ) -> VerifiedSalaryPaymentEvent:
        if token is None or not secrets.compare_digest(
            token,
            self._expected_token,
        ):
            raise SalaryPaymentEventVerificationError

        return VerifiedSalaryPaymentEvent(
            provider=event.provider,
            salary_account_number=event.salary_account_number,
            provider_transaction_reference=(
                event.provider_transaction_reference
            ),
            provider_event_id=event.provider_event_id,
            amount=event.amount,
            currency=event.currency.value,
            expected_salary_day=event.expected_salary_day,
        )
