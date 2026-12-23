"""Passwords, tokens and encryption of third-party credentials.

Key management: one master secret (AGENTOPS_SECRET_KEY) is expanded with HKDF into an encryption key.
Anyone holding both the database and the master secret can decrypt stored credentials, so keep them apart.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
import threading
import time
from collections import defaultdict, deque

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError
from cryptography.fernet import Fernet, InvalidToken, MultiFernet
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

from .config import get_settings
from .errors import AppError

_hasher = PasswordHasher()
# Verified against when the account does not exist, so response time does not reveal which emails are registered.
_DUMMY_HASH = _hasher.hash(secrets.token_urlsafe(16))


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password: str, stored: str | None) -> bool:
    try:
        return _hasher.verify(stored or _DUMMY_HASH, password) and stored is not None
    except (VerificationError, InvalidHashError):
        return False


def new_token(prefix: str = "") -> str:
    return prefix + secrets.token_urlsafe(32)


def hash_token(token: str) -> str:
    """Tokens carry 256 bits of randomness, so a fast hash is sufficient here."""
    return hashlib.sha256(token.encode()).hexdigest()


def _derive(secret: str) -> Fernet:
    key = HKDF(algorithm=hashes.SHA256(), length=32, salt=b"agentops-v1", info=b"credential-encryption").derive(
        secret.encode()
    )
    return Fernet(base64.urlsafe_b64encode(key))


def _cipher() -> MultiFernet:
    settings = get_settings()
    keys = [_derive(settings.resolve_secret_key())]
    if settings.secret_key_previous:
        keys.append(_derive(settings.secret_key_previous))
    return MultiFernet(keys)


def encrypt_secret(value: str) -> str:
    return _cipher().encrypt(value.encode()).decode()


def decrypt_secret(value: str) -> str:
    try:
        return _cipher().decrypt(value.encode()).decode()
    except InvalidToken as exc:
        raise AppError(
            409,
            "credential_unreadable",
            "This credential was encrypted with a different AGENTOPS_SECRET_KEY. Enter it again.",
        ) from exc


def sign_webhook(secret: str, timestamp: str, body: bytes) -> str:
    return hmac.new(secret.encode(), timestamp.encode() + b"." + body, hashlib.sha256).hexdigest()


class RateLimiter:
    """Sliding one-minute window held in memory. Limits are therefore per server process."""

    def __init__(self) -> None:
        self._hits: dict[str, deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    def check(self, key: str, limit: int) -> None:
        now = time.monotonic()
        with self._lock:
            hits = self._hits[key]
            while hits and hits[0] <= now - 60:
                hits.popleft()
            if len(hits) >= limit:
                wait = int(60 - (now - hits[0])) + 1
                raise AppError(429, "rate_limited", f"Too many requests. Try again in {wait} seconds.")
            hits.append(now)
            if len(self._hits) > 10_000:
                for stale in [k for k, v in self._hits.items() if not v or v[-1] <= now - 60]:
                    del self._hits[stale]

    def reset(self) -> None:
        with self._lock:
            self._hits.clear()


limiter = RateLimiter()
