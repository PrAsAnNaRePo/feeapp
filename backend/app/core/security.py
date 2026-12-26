import hmac
import uuid
from datetime import UTC, datetime, timedelta
from typing import Literal

import jwt
from pwdlib import PasswordHash

from app.core.config import settings

TokenType = Literal["access", "refresh"]

_password_hash = PasswordHash.recommended()  # argon2id


def hash_password(password: str) -> str:
    return _password_hash.hash(password)


def verify_password(password: str, hashed: str) -> bool:
    return _password_hash.verify(password, hashed)


# A real hash to compare against when the email doesn't exist, so login takes
# the same time either way and can't be used to discover registered emails.
DUMMY_PASSWORD_HASH = hash_password("dummy-password-for-timing")


class InvalidTokenError(Exception):
    pass


def create_token(admin_id: uuid.UUID, org_id: uuid.UUID, token_type: TokenType) -> str:
    now = datetime.now(UTC)
    ttl = (
        timedelta(minutes=settings.access_token_ttl_minutes)
        if token_type == "access"
        else timedelta(days=settings.refresh_token_ttl_days)
    )
    payload = {
        "sub": str(admin_id),
        "org": str(org_id),
        "type": token_type,
        "iat": now,
        "exp": now + ttl,
        "jti": uuid.uuid4().hex,
    }
    return jwt.encode(payload, settings.jwt_secret, algorithm=settings.jwt_algorithm)


def decode_token(token: str, expected_type: TokenType) -> tuple[uuid.UUID, uuid.UUID]:
    """Return (admin_id, org_id) or raise InvalidTokenError."""
    try:
        payload = jwt.decode(
            token,
            settings.jwt_secret,
            algorithms=[settings.jwt_algorithm],
            options={"require": ["sub", "org", "type", "exp"]},
        )
        if payload["type"] != expected_type:
            raise InvalidTokenError("wrong token type")
        return uuid.UUID(payload["sub"]), uuid.UUID(payload["org"])
    except (jwt.PyJWTError, ValueError, KeyError) as exc:
        raise InvalidTokenError(str(exc)) from exc


# ---- platform owner (the /platform console) --------------------------------------------------
# One short-lived token, no refresh: sign in again each day. A center token can never pass
# for one (different "type", no "org"), and this one can never pass for a center token.


def create_platform_token(admin_id: uuid.UUID) -> str:
    now = datetime.now(UTC)
    payload = {
        "sub": str(admin_id),
        "type": "platform",
        "iat": now,
        "exp": now + timedelta(hours=settings.platform_token_ttl_hours),
        "jti": uuid.uuid4().hex,
    }
    return jwt.encode(payload, settings.jwt_secret, algorithm=settings.jwt_algorithm)


def decode_platform_token(token: str) -> uuid.UUID:
    try:
        payload = jwt.decode(
            token,
            settings.jwt_secret,
            algorithms=[settings.jwt_algorithm],
            options={"require": ["sub", "type", "exp"]},
        )
        if payload["type"] != "platform":
            raise InvalidTokenError("wrong token type")
        return uuid.UUID(payload["sub"])
    except (jwt.PyJWTError, ValueError, KeyError) as exc:
        raise InvalidTokenError(str(exc)) from exc


# ---- parents (the parents' page) -------------------------------------------------------------
# They sign in with a code emailed to them; the token names their email, not an account. It
# can't pass for a center or platform token, and they can't pass for it.


def create_parent_token(email: str) -> str:
    now = datetime.now(UTC)
    payload = {
        "sub": email,
        "type": "parent",
        "iat": now,
        "exp": now + timedelta(days=settings.parent_token_ttl_days),
        "jti": uuid.uuid4().hex,
    }
    return jwt.encode(payload, settings.jwt_secret, algorithm=settings.jwt_algorithm)


def decode_parent_token(token: str) -> str:
    try:
        payload = jwt.decode(
            token,
            settings.jwt_secret,
            algorithms=[settings.jwt_algorithm],
            options={"require": ["sub", "type", "exp"]},
        )
        if payload["type"] != "parent":
            raise InvalidTokenError("wrong token type")
        return str(payload["sub"])
    except (jwt.PyJWTError, KeyError) as exc:
        raise InvalidTokenError(str(exc)) from exc


def hash_login_code(email: str, code: str) -> str:
    """Keyed hash, so a leaked table of codes can't be checked offline."""
    return hmac.new(settings.jwt_secret.encode(), f"{email}:{code}".encode(), "sha256").hexdigest()
