"""Password hashing and JWT access tokens."""

import os
import warnings
from datetime import datetime, timedelta, timezone

import bcrypt
import jwt

_INSECURE_DEV_SECRET = "dev-only-insecure-secret-change-me"

ENVIRONMENT = os.environ.get("ENVIRONMENT", "development").strip().lower()

def resolve_jwt_secret(raw: str | None, environment: str) -> str:
    """Returns the HMAC key to sign access tokens with, or fails closed.

    `raw` is the value of the JWT_SECRET_KEY environment variable (None when
    it is not set at all). An EMPTY or whitespace-only value is treated
    exactly like an unset one: `JWT_SECRET_KEY=` is what an unedited
    .env.example contains, and previously it was accepted as a real (empty)
    secret -- the app booted, even under ENVIRONMENT=production, and then
    every login failed with a 500 because PyJWT refuses an empty key.

    * production: an unset, empty, whitespace-only or development-default
      value is a startup error.
    * anything else: the documented insecure development default is used,
      with a warning, so local development and the test suite need no
      configuration.

    A real value is returned exactly as given. It is deliberately NOT
    stripped: that would silently change the signing key of an existing
    deployment and invalidate every issued token.
    """
    unset = raw is None or not raw.strip()
    if unset or raw == _INSECURE_DEV_SECRET:
        if environment == "production":
            raise RuntimeError(
                "JWT_SECRET_KEY must be set to a real, non-empty secret when "
                "ENVIRONMENT=production (it is missing, empty or whitespace-only, "
                "or still the development default). Generate one with: "
                'python -c "import secrets; print(secrets.token_urlsafe(48))"'
            )
        warnings.warn(
            "JWT_SECRET_KEY is not set (or is empty); using an insecure default. "
            "Set the JWT_SECRET_KEY environment variable before deploying.",
            stacklevel=2,
        )
        return _INSECURE_DEV_SECRET
    return raw


JWT_SECRET_KEY = resolve_jwt_secret(os.environ.get("JWT_SECRET_KEY"), ENVIRONMENT)
JWT_ALGORITHM = "HS256"
ACCESS_TOKEN_EXPIRE_MINUTES = int(
    os.environ.get("ACCESS_TOKEN_EXPIRE_MINUTES", str(60 * 24))
)


PASSWORD_MIN_LENGTH = 8
PASSWORD_POLICY_MESSAGE = (
    f"Password must be at least {PASSWORD_MIN_LENGTH} characters and include "
    "at least one uppercase letter, one lowercase letter, and one number."
)


# bcrypt's own hard limit is 72 BYTES, not characters -- a password with
# multi-byte UTF-8 characters can be well under 72 characters (already
# enforced by RegisterRequest/ResetPasswordRequest's max_length=72) yet
# still exceed 72 bytes once encoded, which makes bcrypt.hashpw raise a
# raw ValueError. Checked here, as part of the one shared policy
# function, so an over-length password is rejected with the ordinary
# policy-violation error instead of ever reaching hash_password.
PASSWORD_MAX_BYTES = 72


def password_meets_policy(password: str) -> bool:
    """The single source of truth for password strength, used by both
    registration and password reset. No special character is required."""
    return (
        len(password) >= PASSWORD_MIN_LENGTH
        and len(password.encode("utf-8")) <= PASSWORD_MAX_BYTES
        and any(c.isupper() for c in password)
        and any(c.islower() for c in password)
        and any(c.isdigit() for c in password)
    )


def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")


def verify_password(password: str, hashed_password: str) -> bool:
    return bcrypt.checkpw(password.encode("utf-8"), hashed_password.encode("utf-8"))


def create_access_token(user_id: str) -> str:
    expires_at = datetime.now(timezone.utc) + timedelta(
        minutes=ACCESS_TOKEN_EXPIRE_MINUTES
    )
    payload = {"sub": user_id, "exp": expires_at}
    return jwt.encode(payload, JWT_SECRET_KEY, algorithm=JWT_ALGORITHM)


def decode_access_token(token: str) -> str:
    """Returns the user id from a valid token. Raises jwt.PyJWTError on failure."""
    payload = jwt.decode(token, JWT_SECRET_KEY, algorithms=[JWT_ALGORITHM])
    return payload["sub"]
