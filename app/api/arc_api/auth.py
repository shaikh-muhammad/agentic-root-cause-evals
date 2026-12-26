"""Passwords and sessions."""

import hashlib
import hmac
import secrets
from datetime import timedelta
from typing import Annotated

from fastapi import Depends
from fastapi.security import APIKeyCookie

from arc_api import clock, db
from arc_api.errors import ApiError
from arc_api.models import Credentials, User

COOKIE = "session"
SESSION_LENGTH = timedelta(hours=12)

# Local demo users. The passwords, engineer-demo and viewer-demo, are public on
# purpose. Only their salted hashes are stored.
DEMO_USERS = [
    (
        "engineer",
        "engineer",
        "572c9287c6b324440ce2a68c4315886c$"
        "7aee2b1bdf4c7cdafffe4ec26c66d054b76c12ab32c48fbd28ee97fee7eb7654",
    ),
    (
        "viewer",
        "viewer",
        "976cb3f578ba73960f15f730a3913a58$"
        "68234eacc87557e2fa2f6628b0c00a2498d497e6b8b94a62ebe11578a6b34557",
    ),
]


def hash_password(password: str, salt: bytes | None = None) -> str:
    salt = salt or secrets.token_bytes(16)
    key = hashlib.scrypt(password.encode(), salt=salt, n=2**14, r=8, p=1, dklen=32)
    return f"{salt.hex()}${key.hex()}"


def check_password(password: str, stored: str) -> bool:
    salt = bytes.fromhex(stored.split("$")[0])
    return hmac.compare_digest(hash_password(password, salt), stored)


# Checked when the user is unknown, so that both answers take the same work.
_NO_USER_HASH = hash_password(secrets.token_hex())


def sign_in(credentials: Credentials) -> tuple[User, str]:
    """Returns the user and the value for the session cookie."""
    row = db.find_user(credentials.username)
    stored = row["password_hash"] if row else _NO_USER_HASH
    if not check_password(credentials.password, stored) or row is None:
        raise ApiError(401, "wrong_credentials", "Wrong username or password.")

    token = secrets.token_urlsafe(32)
    now = clock.now()
    db.add_session(_token_hash(token), row["username"], now, now + SESSION_LENGTH)
    return User(username=row["username"], role=row["role"]), token


def require_user(
    token: Annotated[str | None, Depends(APIKeyCookie(name=COOKIE, auto_error=False))],
) -> User:
    row = db.find_session_user(_token_hash(token), clock.now()) if token else None
    if row is None:
        raise ApiError(401, "not_signed_in", "Sign in first.")
    return User(username=row["username"], role=row["role"])


def require_engineer(user: Annotated[User, Depends(require_user)]) -> User:
    if user.role != "engineer":
        raise ApiError(403, "not_allowed", "Only engineers can do this.")
    return user


def _token_hash(token: str) -> str:
    # The database alone is not enough to take over a session.
    return hashlib.sha256(token.encode()).hexdigest()
