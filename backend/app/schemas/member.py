import uuid
from datetime import datetime
from typing import Annotated, Any

from pydantic import AfterValidator, EmailStr, StringConstraints, model_validator

from app.models.enums import CustomFieldType
from app.schemas.common import IndianMobile, Name, Schema

FieldKey = Annotated[
    str, StringConstraints(pattern=r"^[a-z][a-z0-9_]{0,39}$", strip_whitespace=True)
]
Label = Annotated[str, StringConstraints(min_length=1, max_length=80)]


# ---- custom fields -------------------------------------------------------


class CustomFieldCreate(Schema):
    key: FieldKey
    label: Label
    type: CustomFieldType
    options: list[Label] | None = None
    required: bool = False
    position: int = 0

    @model_validator(mode="after")
    def _options(self) -> "CustomFieldCreate":
        if self.type == CustomFieldType.SELECT:
            if not self.options:
                raise ValueError("select fields need at least one option")
            if len(set(self.options)) != len(self.options):
                raise ValueError("options must be unique")
        elif self.options:
            raise ValueError("options are only allowed for select fields")
        return self


class CustomFieldUpdate(Schema):
    """Key and type are fixed once created (existing member data depends on them)."""

    label: Label | None = None
    options: list[Label] | None = None
    required: bool | None = None
    position: int | None = None


class CustomFieldOut(Schema):
    id: uuid.UUID
    key: str
    label: str
    type: CustomFieldType
    options: list[str] | None
    required: bool
    position: int


# ---- members ---------------------------------------------------------------


# The parent's email: they sign in to the parents' page with it, so it's kept lowercase.
ParentEmail = Annotated[EmailStr, AfterValidator(str.lower)]


class MemberCreate(Schema):
    branch_id: uuid.UUID
    name: Name
    phone: IndianMobile
    guardian_name: Name | None = None
    guardian_phone: IndianMobile | None = None
    email: ParentEmail | None = None
    custom_fields: dict[str, Any] = {}
    wa_opt_in: bool = True


class MemberUpdate(Schema):
    name: Name | None = None
    phone: IndianMobile | None = None
    guardian_name: Name | None = None
    guardian_phone: IndianMobile | None = None
    email: ParentEmail | None = None
    custom_fields: dict[str, Any] | None = None
    wa_opt_in: bool | None = None


class MemberGroupRef(Schema):
    id: uuid.UUID
    name: str


class MemberOut(Schema):
    id: uuid.UUID
    branch_id: uuid.UUID
    name: str
    phone: str
    guardian_name: str | None
    guardian_phone: str | None
    email: str | None
    custom_fields: dict[str, Any]
    wa_opt_in: bool
    groups: list[MemberGroupRef]
    total_due_paise: int  # outstanding across all non-cancelled dues
    total_collected_paise: int
    archived_at: datetime | None
    created_at: datetime
