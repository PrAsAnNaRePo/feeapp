import uuid

from pydantic import EmailStr, Field, field_validator

from app.models.enums import OrgStatus, Role
from app.schemas.branch import BranchOut
from app.schemas.common import Schema


class LoginIn(Schema):
    email: EmailStr
    password: str = Field(max_length=128)

    @field_validator("email")
    @classmethod
    def _lower(cls, v: str) -> str:
        return v.lower()


class RefreshIn(Schema):
    refresh_token: str


class TokenOut(Schema):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"


class OrgOut(Schema):
    id: uuid.UUID
    name: str
    slug: str
    status: OrgStatus


class AdminOut(Schema):
    id: uuid.UUID
    name: str
    email: str
    role: Role


class PasswordIn(Schema):
    current_password: str = Field(max_length=128)
    new_password: str = Field(min_length=8, max_length=128)


class MeOut(Schema):
    admin: AdminOut
    org: OrgOut
    branches: list[BranchOut]
