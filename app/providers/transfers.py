from collections.abc import Sequence
from dataclasses import dataclass
from typing import Protocol

from app.domain.salary import TransferResultStatus
from app.providers.errors import ProviderError


@dataclass(frozen=True)
class BeneficiaryTransferRequest:
    reference: str
    amount: int
    currency: str
    account_number: str
    account_name: str
    bank_code: str
    bank_name: str
    narration: str


@dataclass(frozen=True)
class BeneficiaryTransferResult:
    status: TransferResultStatus
    provider_reference: str | None = None
    failure_reason: str | None = None


class BeneficiaryTransferProvider(Protocol):
    @property
    def provider_name(self) -> str:
        ...

    def send_transfer(
        self,
        request: BeneficiaryTransferRequest,
    ) -> BeneficiaryTransferResult:
        ...

    def get_transfer_status(
        self,
        provider_reference: str,
    ) -> BeneficiaryTransferResult:
        ...


class FakeBeneficiaryTransferProvider:
    def __init__(
        self,
        outcomes: Sequence[TransferResultStatus] | None = None,
    ) -> None:
        self._outcomes = list(outcomes or [])

    @property
    def provider_name(self) -> str:
        return "fake"

    def _next_outcome(self) -> TransferResultStatus:
        if self._outcomes:
            return self._outcomes.pop(0)
        return TransferResultStatus.SUCCEEDED

    def send_transfer(
        self,
        request: BeneficiaryTransferRequest,
    ) -> BeneficiaryTransferResult:
        outcome = self._next_outcome()
        if outcome is TransferResultStatus.SUCCEEDED:
            return BeneficiaryTransferResult(
                status=outcome,
                provider_reference=f"fake-transfer-{request.reference}",
            )
        if outcome is TransferResultStatus.FAILED:
            return BeneficiaryTransferResult(
                status=outcome,
                failure_reason="Beneficiary transfer failed",
            )
        return BeneficiaryTransferResult(
            status=outcome,
            provider_reference=f"fake-transfer-{request.reference}",
            failure_reason="Beneficiary transfer outcome is uncertain",
        )

    def get_transfer_status(
        self,
        provider_reference: str,
    ) -> BeneficiaryTransferResult:
        if self._outcomes:
            outcome = self._outcomes.pop(0)
        else:
            outcome = TransferResultStatus.SUCCEEDED
        if outcome is TransferResultStatus.SUCCEEDED:
            return BeneficiaryTransferResult(
                status=outcome,
                provider_reference=provider_reference,
            )
        if outcome is TransferResultStatus.FAILED:
            return BeneficiaryTransferResult(
                status=outcome,
                provider_reference=provider_reference,
                failure_reason="Beneficiary transfer failed",
            )
        return BeneficiaryTransferResult(
            status=outcome,
            provider_reference=provider_reference,
            failure_reason="Beneficiary transfer outcome is uncertain",
        )


class FailingBeneficiaryTransferProvider:
    @property
    def provider_name(self) -> str:
        return "fake-failing"

    def send_transfer(
        self,
        request: BeneficiaryTransferRequest,
    ) -> BeneficiaryTransferResult:
        raise ProviderError("Beneficiary transfer provider unavailable")

    def get_transfer_status(
        self,
        provider_reference: str,
    ) -> BeneficiaryTransferResult:
        raise ProviderError("Beneficiary transfer provider unavailable")


def get_beneficiary_transfer_provider() -> BeneficiaryTransferProvider:
    return FakeBeneficiaryTransferProvider()
