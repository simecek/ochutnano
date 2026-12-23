"""Login. The password decides the role; there are no user names.

The cookie holds the role, an expiry time and a signature. The signature also covers the
password, so changing a password logs out everyone who used it.
"""

import hashlib
import hmac
import time
from collections import deque
from enum import StrEnum

from fastapi import HTTPException, Request, Response

from app.config import settings

COOKIE = "ochutnano"
MAX_AGE = 365 * 24 * 3600
MAX_FAILURES = 20
FAILURE_WINDOW = 10 * 60

# Wrong passwords in the last few minutes, for everyone together. Slows down guessing;
# people who are already logged in are not affected.
_failures: deque[float] = deque()


class Role(StrEnum):
    owner = "owner"
    friend = "friend"
    good_friend = "good_friend"  # like a friend, but also sees private recipes


class LoginRequired(Exception):
    pass


def _password(role: Role) -> str:
    owner, friend, good = (
        settings.app_password,
        settings.friend_password,
        settings.good_friend_password,
    )
    # A password shared by two roles must never give friends more than they should have,
    # so the role that would let them in too far is switched off.
    if role is Role.owner:
        return owner
    if role is Role.friend:
        return "" if friend == owner else friend
    return "" if good in (owner, friend) else good


def is_configured() -> bool:
    return bool(settings.app_password and settings.session_secret)


def check_password(password: str) -> Role | None:
    if not is_configured() or not password:
        return None
    for role in Role:
        expected = _password(role)
        if expected and hmac.compare_digest(password.encode(), expected.encode()):
            return role
    return None


def too_many_failures() -> bool:
    now = time.monotonic()
    while _failures and now - _failures[0] > FAILURE_WINDOW:
        _failures.popleft()
    return len(_failures) >= MAX_FAILURES


def record_failure() -> None:
    _failures.append(time.monotonic())


def _sign(role: Role, expires: int) -> str:
    message = f"{role}\n{expires}\n{_password(role)}".encode()
    return hmac.new(settings.session_secret.encode(), message, hashlib.sha256).hexdigest()


def make_token(role: Role) -> str:
    expires = int(time.time()) + MAX_AGE
    return f"{role}.{expires}.{_sign(role, expires)}"


def read_token(token: str) -> Role | None:
    try:
        role_text, expires_text, signature = token.split(".")
        role, expires = Role(role_text), int(expires_text)
    except ValueError:
        return None
    if not is_configured() or not _password(role) or expires < time.time():
        return None
    valid = hmac.compare_digest(signature.encode(), _sign(role, expires).encode())
    return role if valid else None


def set_cookie(request: Request, response: Response, role: Role) -> None:
    local = request.url.hostname in ("localhost", "127.0.0.1")
    response.set_cookie(
        COOKIE, make_token(role), max_age=MAX_AGE, httponly=True, samesite="lax", secure=not local
    )


def is_same_origin(request: Request) -> bool:
    """Forms may only be sent from our own pages. The cookie setting SameSite=Lax is not enough,
    because other people's apps live on neighbouring fastapicloud.dev addresses."""
    if site := request.headers.get("sec-fetch-site"):
        return site == "same-origin"
    origin = request.headers.get("origin", "")
    return origin.partition("://")[2] == request.headers.get("host")


def require_login(request: Request) -> Role:
    """Dependency for every page that shows recipes."""
    role = read_token(request.cookies.get(COOKIE, ""))
    if role is None:
        raise LoginRequired
    return role


def require_owner(request: Request) -> Role:
    """Dependency for everything that changes something."""
    role = require_login(request)
    if role is not Role.owner:
        raise HTTPException(403)
    return role
