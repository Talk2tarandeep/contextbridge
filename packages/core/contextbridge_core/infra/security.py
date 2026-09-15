"""Cryptographic helpers: password hashing, token hashing, session JWTs, the local secret."""

import hashlib
import os
import secrets
import stat
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Final

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError

LOGIN_CODE_PREFIX: Final = "cbl_"
API_TOKEN_PREFIX: Final = "cbt_"
REFRESH_TOKEN_PREFIX: Final = "cbr_"
JWT_ALGORITHM: Final = "HS256"
JWT_ISSUER: Final = "contextbridge"
SECRET_FILE: Final = "secret"

_HASHER: Final = PasswordHasher()  # argon2id with the library's recommended parameters


class InvalidSessionToken(Exception):
    """The token is malformed, forged, of the wrong type, or expired."""


def hash_password(password: str) -> str:
    return _HASHER.hash(password)


def verify_password(password_hash: str, password: str) -> bool:
    try:
        return _HASHER.verify(password_hash, password)
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False


def sha256_hex(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def new_login_code() -> str:
    """256 bits of randomness; the prefix lets the log redactor recognize it."""
    return LOGIN_CODE_PREFIX + secrets.token_urlsafe(32)


def new_session_id() -> str:
    return secrets.token_urlsafe(16)


def new_api_token() -> str:
    """256 bits of randomness; the prefix lets the log redactor recognize it (PLAN §18.5)."""
    return API_TOKEN_PREFIX + secrets.token_urlsafe(32)


def new_refresh_token() -> str:
    """256 bits of randomness; the prefix lets the log redactor recognize it (PLAN §18.5)."""
    return REFRESH_TOKEN_PREFIX + secrets.token_urlsafe(32)


def encode_session(
    secret: bytes, *, user_id: str, session_id: str, issued_at: datetime, expires_at: datetime
) -> str:
    claims = {
        "iss": JWT_ISSUER,
        "typ": "session",
        "sub": user_id,
        "sid": session_id,
        "iat": int(issued_at.timestamp()),
        "exp": int(expires_at.timestamp()),
    }
    return jwt.encode(claims, secret, algorithm=JWT_ALGORITHM)


def decode_session(secret: bytes, token: str, *, now: datetime) -> dict[str, Any]:
    """Verify signature, algorithm, issuer and type; check expiry against the injected clock."""
    try:
        claims = jwt.decode(
            token,
            secret,
            algorithms=[JWT_ALGORITHM],
            issuer=JWT_ISSUER,
            options={"require": ["iss", "typ", "sub", "sid", "iat", "exp"], "verify_exp": False},
        )
    except jwt.PyJWTError as exc:
        raise InvalidSessionToken(str(exc)) from exc
    if claims.get("typ") != "session":
        raise InvalidSessionToken("wrong token type")
    if datetime.fromtimestamp(int(claims["exp"]), UTC) <= now:
        raise InvalidSessionToken("expired")
    return claims


def load_or_create_secret(data_dir: Path) -> bytes:
    """Return the local signing secret, creating it (mode 0600) on first use."""
    data_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
    path = data_dir / SECRET_FILE
    try:
        descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:
        mode = stat.S_IMODE(path.stat().st_mode)
        if mode & 0o077:
            os.chmod(path, 0o600)  # tighten permissions that were loosened by hand
        return bytes.fromhex(path.read_text(encoding="ascii").strip())
    with os.fdopen(descriptor, "w", encoding="ascii") as handle:
        handle.write(secrets.token_bytes(32).hex())
    return bytes.fromhex(path.read_text(encoding="ascii").strip())
