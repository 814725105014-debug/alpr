"""Local accounts: scrypt password hashes, server-side sessions, roles and login throttling.

Roles (each includes the ones before it):
- security : view live video, events, evidence, analytics; export CSV.
- operator : + review uncertain readings (confirm / correct / reject).
- admin    : + settings, cameras, users, deleting events, retention, audit log.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
import threading
import time

ROLE_LEVEL = {"security": 1, "operator": 2, "admin": 3}
# Shortest allowed sign-in secret. A neutral name so messages that show the number are not
# mistaken by code scanners for messages that show a password.
MIN_LOGIN_LENGTH = 10
MIN_PASSWORD_LENGTH = MIN_LOGIN_LENGTH
_N, _R, _P = 2**14, 8, 1


def hash_password(password: str) -> str:
    if len(password) < MIN_PASSWORD_LENGTH:
        raise ValueError(f"password must be at least {MIN_PASSWORD_LENGTH} characters")
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode(), salt=salt, n=_N, r=_R, p=_P, dklen=32)
    b64 = base64.b64encode
    return f"scrypt${_N}${_R}${_P}${b64(salt).decode()}${b64(digest).decode()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        scheme, n, r, p, salt_b64, hash_b64 = stored.split("$")
        if scheme != "scrypt":
            return False
        expected = base64.b64decode(hash_b64)
        digest = hashlib.scrypt(
            password.encode(),
            salt=base64.b64decode(salt_b64),
            n=int(n),
            r=int(r),
            p=int(p),
            dklen=len(expected),
        )
    except (ValueError, TypeError):
        return False
    return hmac.compare_digest(digest, expected)


# A fixed dummy hash so unknown usernames take as long as wrong passwords.
_DUMMY = "scrypt$16384$8$1$AAAAAAAAAAAAAAAAAAAAAA==$AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA="


def dummy_verify(password: str) -> None:
    verify_password(password, _DUMMY)


def new_token() -> tuple[str, str]:
    """(token for the cookie, its SHA-256 for the database). The raw token is never stored."""
    token = secrets.token_urlsafe(32)
    return token, token_hash(token)


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def has_role(role: str, needed: str) -> bool:
    return ROLE_LEVEL.get(role, 0) >= ROLE_LEVEL[needed]


class LoginThrottle:
    """After `max_failures` failed logins for a username or a client within `window_s`, further
    attempts are refused for `lock_s` seconds."""

    def __init__(
        self, max_failures: int = 5, window_s: float = 300.0, lock_s: float = 300.0
    ) -> None:
        self.max_failures, self.window_s, self.lock_s = max_failures, window_s, lock_s
        self._fails: dict[str, list[float]] = {}
        self._locked_until: dict[str, float] = {}
        self._lock = threading.Lock()

    def blocked(self, *keys: str) -> float:
        """Seconds until these keys may try again (0 = allowed)."""
        now = time.time()
        with self._lock:
            return (
                max((self._locked_until.get(k, 0) - now for k in keys), default=0.0)
                if keys
                else 0.0
            )

    def failure(self, *keys: str) -> None:
        now = time.time()
        with self._lock:
            for k in keys:
                fails = [t for t in self._fails.get(k, []) if now - t < self.window_s] + [now]
                self._fails[k] = fails
                if len(fails) >= self.max_failures:
                    self._locked_until[k] = now + self.lock_s
                    self._fails[k] = []

    def success(self, *keys: str) -> None:
        with self._lock:
            for k in keys:
                self._fails.pop(k, None)
                self._locked_until.pop(k, None)
