import re
from typing import Annotated

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, StringConstraints


class Schema(BaseModel):
    model_config = ConfigDict(from_attributes=True, str_strip_whitespace=True)


def normalize_indian_mobile(value: str) -> str:
    """Accept common Indian formats and return E.164 (+91XXXXXXXXXX).

    9876543210, 09876543210, 919876543210, +91 98765-43210 -> +919876543210
    """
    digits = re.sub(r"\D", "", value)
    if len(digits) == 12 and digits.startswith("91"):
        digits = digits[2:]
    elif len(digits) == 11 and digits.startswith("0"):
        digits = digits[1:]
    if len(digits) != 10 or digits[0] not in "6789":
        raise ValueError("enter a valid 10-digit Indian mobile number")
    return f"+91{digits}"


IndianMobile = Annotated[str, AfterValidator(normalize_indian_mobile)]

_GSTIN_RE = re.compile(r"^\d{2}[A-Z]{5}\d{4}[A-Z][1-9A-Z]Z[0-9A-Z]$")


def validate_gstin(value: str) -> str:
    value = value.upper()
    if not _GSTIN_RE.fullmatch(value):
        raise ValueError("invalid GSTIN format")
    return value


GSTIN = Annotated[str, AfterValidator(validate_gstin)]

# Money is always integer paise in the API. Rs 1,500.50 -> 150050.
Paise = Annotated[int, Field(ge=0, le=10_000_000_00)]  # up to Rs 1 crore
PositivePaise = Annotated[int, Field(gt=0, le=10_000_000_00)]

Name = Annotated[str, StringConstraints(min_length=1, max_length=120)]


class Page[T](BaseModel):
    items: list[T]
    total: int
    page: int
    page_size: int
