"""Account creation, password hashing, sessions tokens, and preference updates."""

import base64
import hashlib
import hmac
import json
import os
import re
import time

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import settings
from app.models import User

PBKDF2_ITERATIONS = 210_000
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def hash_password(password: str, salt: bytes | None = None) -> str:
    salt = salt or os.urandom(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, PBKDF2_ITERATIONS)
    return f"pbkdf2_sha256${PBKDF2_ITERATIONS}${salt.hex()}${digest.hex()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        algorithm, iterations, salt_hex, digest_hex = stored.split("$")
        if algorithm != "pbkdf2_sha256":
            return False
        digest = hashlib.pbkdf2_hmac(
            "sha256", password.encode(), bytes.fromhex(salt_hex), int(iterations)
        )
        return hmac.compare_digest(digest.hex(), digest_hex)
    except (ValueError, AttributeError):
        return False


def register_user(session: Session, email: str, password: str, display_name: str = "") -> User:
    email = (email or "").strip().lower()
    if not EMAIL_RE.match(email):
        raise ValueError("Enter a valid email address.")
    if len(password or "") < 8:
        raise ValueError("Password must be at least 8 characters.")
    existing = session.scalars(select(User).where(User.email == email)).first()
    if existing is not None:
        raise ValueError("An account with this email already exists.")
    user = User(
        email=email,
        display_name=(display_name or "").strip(),
        password_hash=hash_password(password),
    )
    session.add(user)
    session.commit()
    session.refresh(user)
    return user


def authenticate(session: Session, email: str, password: str) -> User | None:
    email = (email or "").strip().lower()
    user = session.scalars(select(User).where(User.email == email)).first()
    if user is None or not verify_password(password or "", user.password_hash):
        return None
    return user


def _b64encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).decode().rstrip("=")


def _b64decode(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def _sign(payload: str) -> str:
    return hmac.new(settings.secret_key.encode(), payload.encode(), hashlib.sha256).hexdigest()


def make_session_token(user_id: int, expires_seconds: int = 300) -> str:
    """Short-lived token that hands a fresh login from the form to the cookie page."""
    payload = _b64encode(
        json.dumps({"uid": int(user_id), "exp": int(time.time()) + expires_seconds}).encode()
    )
    return f"{payload}.{_sign(payload)}"


def verify_session_token(token: str) -> int | None:
    try:
        payload, signature = (token or "").split(".", 1)
        if not hmac.compare_digest(signature, _sign(payload)):
            return None
        data = json.loads(_b64decode(payload))
        if int(data.get("exp", 0)) < int(time.time()):
            return None
        return int(data["uid"])
    except (ValueError, KeyError, TypeError, json.JSONDecodeError):
        return None


def make_reset_token(email: str, expires_seconds: int = 3600) -> str:
    payload = _b64encode(
        json.dumps({"email": email.lower(), "exp": int(time.time()) + expires_seconds}).encode()
    )
    signature = hmac.new(settings.secret_key.encode(), payload.encode(), hashlib.sha256).hexdigest()
    return f"{payload}.{signature}"


def verify_reset_token(token: str) -> str | None:
    try:
        payload, signature = token.split(".", 1)
        expected = hmac.new(
            settings.secret_key.encode(), payload.encode(), hashlib.sha256
        ).hexdigest()
        if not hmac.compare_digest(signature, expected):
            return None
        data = json.loads(_b64decode(payload))
        if int(data.get("exp", 0)) < int(time.time()):
            return None
        return str(data.get("email", "")).lower() or None
    except (ValueError, KeyError, json.JSONDecodeError):
        return None


def reset_password(session: Session, token: str, new_password: str) -> User:
    email = verify_reset_token(token)
    if not email:
        raise ValueError("This reset link is invalid or has expired.")
    if len(new_password or "") < 8:
        raise ValueError("Password must be at least 8 characters.")
    user = session.scalars(select(User).where(User.email == email)).first()
    if user is None:
        raise ValueError("Account not found.")
    user.password_hash = hash_password(new_password)
    session.commit()
    return user


def update_preferences(session: Session, user: User, **fields) -> User:
    allowed = {
        "display_name",
        "risk_tolerance",
        "target_roi_min",
        "buying_budget",
        "preferred_categories",
        "preferred_marketplaces",
        "geography",
        "desired_liquidity",
        "experience_level",
        "preferred_item_size",
        "available_storage",
    }
    for key, value in fields.items():
        if key in allowed:
            setattr(user, key, value)
    session.commit()
    session.refresh(user)
    return user
