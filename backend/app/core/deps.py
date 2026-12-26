from typing import Annotated

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_session
from app.core.security import InvalidTokenError, decode_platform_token, decode_token
from app.models import Admin, Organization, PlatformAdmin
from app.models.enums import OrgStatus, Role

SessionDep = Annotated[AsyncSession, Depends(get_session)]

_bearer = HTTPBearer(auto_error=False)

_UNAUTHORIZED = HTTPException(
    status_code=status.HTTP_401_UNAUTHORIZED,
    detail="not authenticated",
    headers={"WWW-Authenticate": "Bearer"},
)


async def get_current_user(
    session: SessionDep,
    creds: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
) -> Admin:
    if creds is None:
        raise _UNAUTHORIZED
    try:
        admin_id, org_id = decode_token(creds.credentials, expected_type="access")
    except InvalidTokenError:
        raise _UNAUTHORIZED from None
    admin = await session.get(Admin, admin_id)
    if admin is None or not admin.is_active or admin.org_id != org_id:
        raise _UNAUTHORIZED
    if await center_suspended(session, org_id):  # signs everyone out at once
        raise _UNAUTHORIZED
    return admin


async def center_suspended(session: AsyncSession, org_id) -> bool:
    org = await session.get(Organization, org_id)
    return org is None or org.status == OrgStatus.SUSPENDED


CurrentUser = Annotated[Admin, Depends(get_current_user)]  # owner or teacher


async def get_current_admin(user: CurrentUser) -> Admin:
    """Owners only. Every endpoint uses this unless it opts teachers in with CurrentUser."""
    if user.role != Role.OWNER:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "only the center's owner can do this")
    return user


CurrentAdmin = Annotated[Admin, Depends(get_current_admin)]


async def get_platform_admin(
    session: SessionDep,
    creds: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
) -> PlatformAdmin:
    """The platform owner (the /platform console). Center logins never pass."""
    if creds is None:
        raise _UNAUTHORIZED
    try:
        admin_id = decode_platform_token(creds.credentials)
    except InvalidTokenError:
        raise _UNAUTHORIZED from None
    admin = await session.get(PlatformAdmin, admin_id)
    if admin is None:
        raise _UNAUTHORIZED
    return admin


CurrentPlatformAdmin = Annotated[PlatformAdmin, Depends(get_platform_admin)]
