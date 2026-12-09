from enum import StrEnum


class WalletCategory(StrEnum):
    SAVINGS = "savings"
    BILLS = "bills"
    FOOD = "food"
    TRANSPORT = "transport"
    ENTERTAINMENT = "entertainment"
    HEALTH = "health"
    EDUCATION = "education"
    OTHER = "other"


class Currency(StrEnum):
    NGN = "NGN"


WALLET_CATEGORY_VALUES = tuple(category.value for category in WalletCategory)
CURRENCY_VALUES = tuple(currency.value for currency in Currency)
