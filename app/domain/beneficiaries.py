import re

BANK_CODE_PATTERN = r"^[A-Z0-9][A-Z0-9_-]{0,31}$"
_BANK_CODE_REGEX = re.compile(BANK_CODE_PATTERN)


def mask_account_number(account_number: str) -> str:
    visible = account_number[-4:]
    return f"{'*' * (len(account_number) - len(visible))}{visible}"


def normalize_bank_code(value: str) -> str:
    if any(ord(character) < 32 or ord(character) == 127 for character in value):
        raise ValueError("Bank code must not contain control characters")

    normalized = value.strip().upper()
    if not normalized or _BANK_CODE_REGEX.fullmatch(normalized) is None:
        raise ValueError(
            "Bank code must be 1-32 alphanumeric characters, hyphens or underscores"
        )
    return normalized
