import logging

import pytest
from fastapi import HTTPException
from pydantic import ValidationError

from src.apps.core.config import Settings, settings
from src.apps.core import rate_limit
from src.apps.core.security import hash_otp, hash_password, verify_otp, verify_password
from src.apps.core.rate_limit import auth_rate_limit
from src.apps.services.auth.email_service import send_password_reset_otp


@pytest.mark.asyncio
async def test_unconfigured_email_service_never_logs_otp(monkeypatch, caplog) -> None:
    monkeypatch.setattr(settings, "SENDGRID_API_KEY", None)
    monkeypatch.setattr(settings, "SENDGRID_FROM_EMAIL", None)
    otp = "739204"

    with caplog.at_level(logging.INFO):
        await send_password_reset_otp("person@example.com", otp)

    assert otp not in caplog.text
    assert "password reset email was not sent" in caplog.text


def test_production_settings_reject_wildcard_cors() -> None:
    with pytest.raises(ValidationError, match="CORS_ORIGINS"):
        Settings(
            APP_ENV="production",
            DATABASE_URL="postgresql+asyncpg://test:test@localhost/test",
            SUPABASE_URL="https://example.supabase.co",
            SUPABASE_KEY="test-key",
            JWT_SECRET_KEY="x" * 32,
            OTP_SECRET_KEY="test-otp-secret",
            CORS_ORIGINS="*",
        )


def test_password_and_otp_secrets_are_hashed() -> None:
    password_hash = hash_password("StrongPassword123")
    otp_hash = hash_otp("739204")

    assert password_hash.startswith("$argon2id$")
    assert verify_password("StrongPassword123", password_hash)
    assert otp_hash != "739204"
    assert verify_otp("739204", otp_hash)


def test_auth_rate_limit_can_be_disabled_by_setting(monkeypatch) -> None:
    monkeypatch.setattr(settings, "RATE_LIMIT_ENABLED", False)
    auth_rate_limit("test-auth-rate-limit")


def test_auth_rate_limit_rejects_requests_over_limit(monkeypatch) -> None:
    monkeypatch.setattr(settings, "RATE_LIMIT_ENABLED", True)
    monkeypatch.setattr(settings, "AUTH_RATE_LIMIT_REQUESTS", 1)
    monkeypatch.setattr(settings, "AUTH_RATE_LIMIT_WINDOW", 60)
    monkeypatch.setattr(rate_limit, "_rate_limiter", rate_limit.RateLimiter())

    rate_limit.auth_rate_limit("test-auth-rate-limit-enforced")
    with pytest.raises(HTTPException) as error:
        rate_limit.auth_rate_limit("test-auth-rate-limit-enforced")

    assert error.value.status_code == 429
