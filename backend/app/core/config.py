from functools import lru_cache
from typing import Literal

from pydantic import field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

_DEV_SECRET = "dev-only-insecure-secret-change-me"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    app_name: str = "FeeLink API"
    # staging: an online test copy (fake payments, messages only logged) that still needs a
    # real JWT_SECRET. production: also needs live Cashfree, WhatsApp and email.
    environment: Literal["local", "test", "staging", "production"] = "local"

    database_url: str = "postgresql+asyncpg://feeapp:feeapp@localhost:5432/feeapp"
    db_echo: bool = False
    redis_url: str = "redis://localhost:6379/0"

    jwt_secret: str = _DEV_SECRET
    jwt_algorithm: str = "HS256"
    access_token_ttl_minutes: int = 60
    refresh_token_ttl_days: int = 30
    platform_token_ttl_hours: int = 12
    parent_token_ttl_days: int = 30  # parents sign in with an emailed code, then stay in

    cors_origins: list[str] = ["http://localhost:3000"]
    # Where parents open links (/pay/{token}, /invoice/{token}) - the frontend.
    public_app_url: str = "http://localhost:3000"
    # Where Cashfree sends webhooks - this API, reachable from the internet.
    public_api_url: str = "http://localhost:8000"

    # Payments. "fake" works with no credentials (local dev / tests).
    payment_gateway: Literal["fake", "cashfree"] = "fake"
    cashfree_env: Literal["sandbox", "production"] = "sandbox"
    cashfree_partner_api_key: str = ""
    cashfree_api_version: str = "2025-01-01"

    # WhatsApp. "console" just logs messages (no credentials needed).
    whatsapp_provider: Literal["console", "meta"] = "console"
    whatsapp_token: str = ""
    whatsapp_phone_number_id: str = ""
    whatsapp_api_version: str = "v21.0"
    whatsapp_template_language: str = "en"

    # Email (parents' sign-in codes). "console" just logs emails (no credentials needed).
    email_provider: Literal["console", "zeptomail"] = "console"
    zeptomail_url: str = "https://api.zeptomail.in/v1.1/email"  # .com for non-India accounts
    zeptomail_token: str = ""
    email_from_address: str = ""  # e.g. login@yourdomain.in, on a domain verified in ZeptoMail
    email_from_name: str = "FeeLink"

    # Automatic messaging
    link_lead_days: int = 3  # send a due's payment link this many days before it's due
    message_window_start_hour: int = 9  # IST; automatic messages only inside this window
    message_window_end_hour: int = 20
    manual_reminder_cooldown_hours: int = 12

    @field_validator("database_url")
    @classmethod
    def _async_driver(cls, v: str) -> str:
        """Hosts (Railway, Render...) hand out postgres:// or postgresql:// URLs; use asyncpg."""
        for prefix in ("postgres://", "postgresql://"):
            if v.startswith(prefix):
                return "postgresql+asyncpg://" + v.removeprefix(prefix)
        return v

    @model_validator(mode="after")
    def _check_production(self) -> "Settings":
        if self.environment not in ("staging", "production"):
            return self
        problems = []
        if self.jwt_secret == _DEV_SECRET or len(self.jwt_secret) < 32:
            problems.append("JWT_SECRET must be set to a long random value (32+ characters)")
        if self.environment == "staging":
            if problems:
                raise ValueError("; ".join(problems))
            return self
        if self.payment_gateway != "cashfree" or not self.cashfree_partner_api_key:
            problems.append("PAYMENT_GATEWAY=cashfree and CASHFREE_PARTNER_API_KEY are required")
        if self.whatsapp_provider != "meta" or not self.whatsapp_token:
            problems.append("WHATSAPP_PROVIDER=meta and WHATSAPP_TOKEN are required")
        if self.email_provider != "zeptomail" or not (
            self.zeptomail_token and self.email_from_address
        ):
            problems.append(
                "EMAIL_PROVIDER=zeptomail, ZEPTOMAIL_TOKEN and EMAIL_FROM_ADDRESS are required"
            )
        if problems:
            raise ValueError("; ".join(problems))
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
