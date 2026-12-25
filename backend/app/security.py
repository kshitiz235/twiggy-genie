"""Password hashing and login tokens."""
from datetime import UTC, datetime, timedelta

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import VerificationError

from app.config import settings

_hasher = PasswordHasher()  # Argon2id: deliberately slow, so stolen hashes are hard to crack
_ALGORITHM = "HS256"

# Checked when an email is unknown, so both kinds of failed login take the same time.
_DUMMY_HASH = _hasher.hash("no user has this password")


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password: str, password_hash: str | None) -> bool:
    try:
        matches = _hasher.verify(password_hash or _DUMMY_HASH, password)
    except VerificationError:
        return False
    return matches and password_hash is not None


def create_token(user_id: int, lifetime: timedelta = timedelta(days=30)) -> str:
    """A signed note saying who the user is. Anyone can read it; only we can make one."""
    claims = {"sub": str(user_id), "exp": datetime.now(UTC) + lifetime}
    return jwt.encode(claims, settings.jwt_secret, algorithm=_ALGORITHM)


def read_token(token: str) -> int | None:
    """The user id, or None if the token is forged, damaged or expired."""
    try:
        claims = jwt.decode(
            token, settings.jwt_secret, algorithms=[_ALGORITHM], options={"require": ["sub", "exp"]}
        )
        return int(claims["sub"])
    except (jwt.InvalidTokenError, ValueError):
        return None
