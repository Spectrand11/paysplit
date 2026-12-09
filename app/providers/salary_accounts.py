from dataclasses import dataclass
import uuid
from typing import Protocol

from app.domain.wallets import Currency
from app.providers.errors import ProviderError


@dataclass(frozen=True)
class SalaryAccountProvisionRequest:
    user_id: uuid.UUID
    user_email: str
    account_name: str
    currency: str


@dataclass(frozen=True)
class ProvisionedSalaryAccount:
    provider: str
    provider_reference: str
    account_number: str
    account_name: str
    bank_name: str
    bank_code: str | None


class SalaryAccountProvider(Protocol):
    @property
    def provider_name(self) -> str:
        ...

    def provision_account(
        self,
        request: SalaryAccountProvisionRequest,
    ) -> ProvisionedSalaryAccount:
        ...


class FakeSalaryAccountProvider:
    @property
    def provider_name(self) -> str:
        return "fake"

    def provision_account(
        self,
        request: SalaryAccountProvisionRequest,
    ) -> ProvisionedSalaryAccount:
        account_number = f"99{request.user_id.int % 100_000_000:08d}"
        return ProvisionedSalaryAccount(
            provider=self.provider_name,
            provider_reference=f"fake-salary-{request.user_id.hex}",
            account_number=account_number,
            account_name=request.account_name,
            bank_name="PaySplit Test Bank",
            bank_code="999",
        )


class FailingSalaryAccountProvider:
    @property
    def provider_name(self) -> str:
        return "fake-failing"

    def provision_account(
        self,
        request: SalaryAccountProvisionRequest,
    ) -> ProvisionedSalaryAccount:
        raise ProviderError("Salary account provisioning failed")


def get_salary_account_provider() -> SalaryAccountProvider:
    return FakeSalaryAccountProvider()


def default_salary_account_currency() -> str:
    return Currency.NGN.value
