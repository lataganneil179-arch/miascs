"""Password hashing and session tokens."""

from datetime import datetime, timedelta, timezone
from typing import Any

import bcrypt
import jwt

from .config import get_settings

ALGORITHM = "HS256"


def password_strength_error(password: str) -> str | None:
    if len(password) < 12:
        return "Password must be at least 12 characters"
    if not any(character.islower() for character in password):
        return "Password must include a lowercase letter"
    if not any(character.isupper() for character in password):
        return "Password must include an uppercase letter"
    if not any(character.isdigit() for character in password):
        return "Password must include a number"
    if not any(not character.isalnum() for character in password):
        return "Password must include a symbol"
    if len(password.encode("utf-8")) > 72:
        return "Password must be at most 72 bytes"
    return None


def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")


def verify_password(password: str, password_hash: str) -> bool:
    try:
        return bcrypt.checkpw(password.encode("utf-8"), password_hash.encode("utf-8"))
    except ValueError:
        return False


def create_token(subject: str, role: str) -> str:
    settings = get_settings()
    now = datetime.now(timezone.utc)
    payload = {
        "sub": subject,
        "role": role,
        "iat": now,
        "exp": now + timedelta(minutes=settings.jwt_expires_minutes),
    }
    return jwt.encode(payload, settings.jwt_secret, algorithm=ALGORITHM)


def decode_token(token: str) -> dict[str, Any]:
    settings = get_settings()
    return jwt.decode(
        token,
        settings.jwt_secret,
        algorithms=[ALGORITHM],
        options={"require": ["exp", "iat", "sub"]},
    )
