from enum import StrEnum


class SalaryAccountStatus(StrEnum):
    PENDING = "pending"
    ACTIVE = "active"
    FAILED = "failed"
    CLOSED = "closed"


SALARY_ACCOUNT_STATUS_VALUES = tuple(
    status.value for status in SalaryAccountStatus
)


class SalaryPaymentStatus(StrEnum):
    PENDING = "pending"
    CONFIRMED = "confirmed"
    FAILED = "failed"
    REVERSED = "reversed"


SALARY_PAYMENT_STATUS_VALUES = tuple(
    status.value for status in SalaryPaymentStatus
)

SALARY_PAYMENT_TRANSITIONS = {
    SalaryPaymentStatus.PENDING.value: {
        SalaryPaymentStatus.CONFIRMED.value,
        SalaryPaymentStatus.FAILED.value,
    },
    SalaryPaymentStatus.CONFIRMED.value: {
        SalaryPaymentStatus.REVERSED.value,
    },
    SalaryPaymentStatus.FAILED.value: set(),
    SalaryPaymentStatus.REVERSED.value: set(),
}


class SplitExecutionTrigger(StrEnum):
    AUTOMATIC = "automatic"
    MANUAL = "manual"


SPLIT_EXECUTION_TRIGGER_VALUES = tuple(
    trigger.value for trigger in SplitExecutionTrigger
)


class SplitExecutionStatus(StrEnum):
    COMPLETED = "completed"
    PARTIALLY_COMPLETED = "partially_completed"
    FAILED = "failed"


SPLIT_EXECUTION_STATUS_VALUES = tuple(
    status.value for status in SplitExecutionStatus
)


class SplitAllocationStatus(StrEnum):
    SUCCEEDED = "succeeded"
    SKIPPED = "skipped"
    FAILED = "failed"
    UNCERTAIN = "uncertain"


SPLIT_ALLOCATION_STATUS_VALUES = tuple(
    status.value for status in SplitAllocationStatus
)


class BeneficiaryTransferStatus(StrEnum):
    PENDING = "pending"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    UNCERTAIN = "uncertain"


BENEFICIARY_TRANSFER_STATUS_VALUES = tuple(
    status.value for status in BeneficiaryTransferStatus
)


class TransferResultStatus(StrEnum):
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    UNCERTAIN = "uncertain"


class LedgerDirection(StrEnum):
    DEBIT = "debit"
    CREDIT = "credit"


LEDGER_DIRECTION_VALUES = tuple(
    direction.value for direction in LedgerDirection
)


class LedgerAccountType(StrEnum):
    ASSET = "asset"
    LIABILITY = "liability"
    EQUITY = "equity"
    REVENUE = "revenue"
    EXPENSE = "expense"


LEDGER_ACCOUNT_TYPE_VALUES = tuple(
    account_type.value for account_type in LedgerAccountType
)


class NormalBalance(StrEnum):
    DEBIT = "debit"
    CREDIT = "credit"


NORMAL_BALANCE_VALUES = tuple(
    balance.value for balance in NormalBalance
)


SYSTEM_SALARY_RECEIPTS_CODE = "system:salary_receipts"

EXPECTED_SALARY_DAY_MIN = 1
EXPECTED_SALARY_DAY_MAX = 31
