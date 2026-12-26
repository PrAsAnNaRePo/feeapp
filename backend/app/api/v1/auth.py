from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel, EmailStr, field_validator
from sqlalchemy import select
from sqlalchemy.orm import selectinload
from starlette.concurrency import run_in_threadpool

from app.core.deps import CurrentUser, SessionDep, center_suspended
from app.core.security import (
    DUMMY_PASSWORD_HASH,
    InvalidTokenError,
    create_token,
    decode_token,
    hash_password,
    verify_password,
)
from app.models import Admin, Member, Organization
from app.schemas.auth import (
    AdminOut,
    LoginIn,
    MeOut,
    OrgOut,
    PasswordIn,
    RefreshIn,
    TokenOut,
)
from app.schemas.branch import BranchOut
from app.services.common import unprocessable, utc_now

router = APIRouter(tags=["auth"])

_BAD_LOGIN = HTTPException(status.HTTP_401_UNAUTHORIZED, "invalid email or password")
_BAD_REFRESH = HTTPException(status.HTTP_401_UNAUTHORIZED, "invalid or expired refresh token")
_SUSPENDED = HTTPException(
    status.HTTP_403_FORBIDDEN, "this center's account is suspended. Please contact FeeLink."
)


def _tokens(admin: Admin) -> TokenOut:
    return TokenOut(
        access_token=create_token(admin.id, admin.org_id, "access"),
        refresh_token=create_token(admin.id, admin.org_id, "refresh"),
    )


@router.post("/auth/login", response_model=TokenOut)
async def login(body: LoginIn, session: SessionDep) -> TokenOut:
    admin = await session.scalar(select(Admin).where(Admin.email == body.email))
    ok = await run_in_threadpool(
        verify_password, body.password, admin.password_hash if admin else DUMMY_PASSWORD_HASH
    )
    if admin is None or not ok or not admin.is_active:
        raise _BAD_LOGIN
    if await center_suspended(session, admin.org_id):
        raise _SUSPENDED
    admin.last_login_at = utc_now()
    await session.commit()
    return _tokens(admin)


class LookupIn(BaseModel):
    email: EmailStr

    @field_validator("email")
    @classmethod
    def _lower(cls, v: str) -> str:
        return v.lower()


class LookupOut(BaseModel):
    password: bool  # a center owner or teacher: sign in with a password
    code: bool  # a parent on file at some center: sign in with an emailed code


@router.post("/auth/lookup", response_model=LookupOut)
async def lookup(body: LookupIn, session: SessionDep) -> LookupOut:
    """The shared sign-in page asks for the email first, then shows the right next step.
    shortcut: this tells anyone whether an email is on file; rate-limit it before launch."""
    staff = await session.scalar(
        select(Admin.id).where(Admin.email == body.email, Admin.is_active.is_(True))
    )
    parent = await session.scalar(
        select(Member.id).where(Member.email == body.email, Member.archived_at.is_(None)).limit(1)
    )
    return LookupOut(password=staff is not None, code=parent is not None)


@router.post("/auth/refresh", response_model=TokenOut)
async def refresh(body: RefreshIn, session: SessionDep) -> TokenOut:
    try:
        admin_id, org_id = decode_token(body.refresh_token, expected_type="refresh")
    except InvalidTokenError:
        raise _BAD_REFRESH from None
    admin = await session.get(Admin, admin_id)
    if admin is None or not admin.is_active or admin.org_id != org_id:
        raise _BAD_REFRESH
    if await center_suspended(session, org_id):
        raise _SUSPENDED
    return _tokens(admin)


@router.get("/me", response_model=MeOut)
async def me(admin: CurrentUser, session: SessionDep) -> MeOut:
    org = await session.scalar(
        select(Organization)
        .where(Organization.id == admin.org_id)
        .options(selectinload(Organization.branches))
    )
    assert org is not None
    return MeOut(
        admin=AdminOut.model_validate(admin),
        org=OrgOut.model_validate(org),
        branches=[BranchOut.model_validate(b) for b in org.branches],
    )


@router.post("/auth/password", status_code=status.HTTP_204_NO_CONTENT)
async def change_password(body: PasswordIn, user: CurrentUser, session: SessionDep) -> None:
    """Change your own password (owners and teachers)."""
    if not await run_in_threadpool(verify_password, body.current_password, user.password_hash):
        raise unprocessable("current password is wrong")
    user.password_hash = await run_in_threadpool(hash_password, body.new_password)
    await session.commit()
