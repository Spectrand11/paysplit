from enum import StrEnum


class SplitAllocationType(StrEnum):
    FIXED = "fixed"
    PERCENTAGE = "percentage"


SPLIT_ALLOCATION_TYPE_VALUES = tuple(
    allocation_type.value for allocation_type in SplitAllocationType
)

PRIORITY_MIN = 1
PRIORITY_MAX = 10
