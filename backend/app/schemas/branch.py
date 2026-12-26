import uuid
from datetime import datetime
from typing import Annotated

from pydantic import BeforeValidator, StringConstraints, model_validator

from app.models.enums import GstPricing
from app.schemas.common import GSTIN, Name, Schema

StateCode = Annotated[str, StringConstraints(pattern=r"^\d{2}$")]
# Invoice numbers must be <= 16 chars: PREFIX/26-27/NNNNN -> prefix max 4.
InvoicePrefix = Annotated[
    str,
    StringConstraints(pattern=r"^[A-Z0-9]{1,4}$"),
    BeforeValidator(lambda v: v.strip().upper() if isinstance(v, str) else v),
]


def _check_gst(gstin: str | None, state_code: str | None) -> None:
    if gstin and state_code and gstin[:2] != state_code:
        raise ValueError("state_code must match the first two digits of the GSTIN")


class BranchBase(Schema):
    legal_name: Annotated[str, StringConstraints(max_length=200)] | None = None
    address: Annotated[str, StringConstraints(max_length=500)] | None = None
    state_code: StateCode | None = None
    gstin: GSTIN | None = None
    gst_pricing: GstPricing = GstPricing.INCLUSIVE
    auto_send_links: bool = True


class BranchCreate(BranchBase):
    name: Name
    invoice_prefix: InvoicePrefix | None = None  # auto-generated when omitted

    @model_validator(mode="after")
    def _gst(self) -> "BranchCreate":
        _check_gst(self.gstin, self.state_code)
        if self.gstin and not self.state_code:
            self.state_code = self.gstin[:2]
        return self


class BranchUpdate(Schema):
    name: Name | None = None
    legal_name: Annotated[str, StringConstraints(max_length=200)] | None = None
    address: Annotated[str, StringConstraints(max_length=500)] | None = None
    state_code: StateCode | None = None
    gstin: GSTIN | None = None
    gst_pricing: GstPricing | None = None
    invoice_prefix: InvoicePrefix | None = None
    auto_send_links: bool | None = None


class BranchOut(Schema):
    id: uuid.UUID
    name: str
    legal_name: str | None
    address: str | None
    state_code: str | None
    gstin: str | None
    gst_pricing: GstPricing
    invoice_prefix: str
    timezone: str
    auto_send_links: bool
    has_payment_account: bool  # Cashfree merchant linked (needed for online payments)
    created_at: datetime
