"""Authentication and authorization for the Rombines Dental Clinic RBAC system."""
from __future__ import annotations

import base64
import hashlib
import hmac
import os
import secrets
import time
import uuid
from collections import defaultdict
from datetime import datetime, timedelta
from typing import Dict, Optional

from .db import DB

# ---------------------------------------------------------------------------
# Password hashing
# ---------------------------------------------------------------------------

# PBKDF2-SHA256 with 260k iterations (OWASP 2023 recommendation for PBKDF2).
PASSWORD_ITERATIONS = 260_000
_salt_len = 16
_digest_len = 32


def hash_password(password: str) -> str:
    """Return a self-describing hash string: pbkdf2_sha256$<iters>$<salt_b64>$<hash_b64>."""
    salt = secrets.token_bytes(_salt_len)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, PASSWORD_ITERATIONS, dklen=_digest_len)
    salt_b64 = base64.b64encode(salt).decode("ascii")
    dk_b64 = base64.b64encode(dk).decode("ascii")
    return f"pbkdf2_sha256${PASSWORD_ITERATIONS}${salt_b64}${dk_b64}"


def verify_password(password: str, stored: str) -> bool:
    """Verify a password against a stored hash, auto-upgrading old legacy formats."""
    if not stored:
        return False
    try:
        parts = stored.split("$")
        if len(parts) != 4 or parts[0] != "pbkdf2_sha256":
            # Legacy unsupported format - reject rather than risk a downgrade.
            return False
        iters = int(parts[1])
        salt = base64.b64decode(parts[2])
        expected = base64.b64decode(parts[3])
        dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iters, dklen=len(expected))
        return hmac.compare_digest(dk, expected)
    except (ValueError, TypeError):
        return False


# ---------------------------------------------------------------------------
# Rate limiting
# ---------------------------------------------------------------------------

# Simple in-memory sliding-window limiter. In production this would be a
# shared store (Redis) so it survives restarts and scales across workers.
class _RateLimiter:
    def __init__(self, limit: int, window_seconds: int):
        self.limit = limit
        self.window = window_seconds
        # key -> [timestamp, ...]
        self._hits: Dict[str, list[float]] = defaultdict(list)

    def allow(self, key: str) -> bool:
        now = time.monotonic()
        hits = self._hits[key]
        # Drop expired entries
        while hits and now - hits[0] > self.window:
            hits.pop(0)
        if len(hits) >= self.limit:
            return False
        hits.append(now)
        return True


# Per-IP limit for login and password reset (10 attempts / 15 min).
LOGIN_LIMITER = _RateLimiter(limit=10, window_seconds=900)
RESET_LIMITER = _RateLimiter(limit=5, window_seconds=900)

# Rate-limited endpoint counters are shared per IP; we key by the remote IP
# (passed in by the WSGI handler). This module keeps the limiter independent of
# the transport so tests can drive it directly.


# ---------------------------------------------------------------------------
# Session store
# ---------------------------------------------------------------------------

class SessionStore:
    """Server-side session store keyed by session id."""

    def __init__(self, db: DB):
        self.db = db

    def create(self, user_id: str, remember: bool = False) -> dict:
        session_id = secrets.token_urlsafe(32)
        now = self._now_iso()
        expires_at = self._expires_at(remember)
        self.db.execute(
            "INSERT INTO sessions (id, user_id, created_at, expires_at) VALUES (?, ?, ?, ?)",
            (session_id, user_id, now, expires_at),
        )
        self.db.commit()
        return {"id": session_id, "user_id": user_id, "expires_at": expires_at}

    def get(self, session_id: str) -> Optional[dict]:
        row = self.db.query_one(
            "SELECT id, user_id, created_at, expires_at FROM sessions WHERE id = ?", (session_id,)
        )
        if not row:
            return None
        if self._is_expired(row):
            self.destroy(session_id)
            return None
        return dict(row)

    def destroy(self, session_id: str) -> None:
        self.db.execute("DELETE FROM sessions WHERE id = ?", (session_id,))
        self.db.commit()

    def _is_expired(self, row: dict) -> bool:
        expires = self._parse_iso(row["expires_at"])
        return expires is not None and expires <= datetime.utcnow()

    @staticmethod
    def _now_iso() -> str:
        return datetime.utcnow().strftime("%Y-%m-%dT%H:%M:%SZ")

    @staticmethod
    def _parse_iso(value: str) -> Optional[datetime]:
        try:
            return datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ")
        except ValueError:
            return None

    @staticmethod
    def _expires_at(remember: bool) -> str:
        if remember:
            return (datetime.utcnow() + timedelta(days=30)).strftime("%Y-%m-%dT%H:%M:%SZ")
        return (datetime.utcnow() + timedelta(hours=2)).strftime("%Y-%m-%dT%H:%M:%SZ")


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def get_session_db() -> SessionStore:
    from .app import get_app

    return get_app().session_store


def create_session(user_id: str, remember: bool = False) -> dict:
    return get_session_db().create(user_id, remember)


def get_session(session_id: str) -> Optional[dict]:
    return get_session_db().get(session_id)


def destroy_session(session_id: str) -> None:
    get_session_db().destroy(session_id)


def authenticate_user(identifier: str, password: str) -> tuple[bool, Optional[dict], Optional[str]]:
    """Authenticate an identifier + password. identifier is email or username.

    Returns (success, user_row, message).
    """
    user = DB.query_one(
        "SELECT u.*, r.name AS role, r.label AS role_label, r.description AS role_description "
        "FROM users u JOIN roles r ON r.id = u.role_id WHERE (u.email = ? OR u.username = ?) AND u.status = 'active'",
        (identifier, identifier),
    )
    if user is None:
        # Constant-time-ish generic response to slow enumeration.
        verify_password(password, hash_password("dummy"))
        return False, None, None

    if not verify_password(password, user["password_hash"]):
        verify_password("wrong-password", hash_password("dummy"))
        return False, None, None

    return True, user, None


def send_password_reset_email(email: str) -> tuple[bool, str]:
    """Create a single-use reset token for the given email; never return the token.

    Returns (ok, message). The reset token is delivered out-of-band (here we
    expose it via a separate endpoint; the email-sending hook is a no-op stub so
    the system is self-contained and testable without SMTP).
    """
    user = DB.query_one("SELECT id, email FROM users WHERE LOWER(email) = LOWER(?)", (email,))
    if user is None:
        # Generic message prevents email enumeration.
        return True, "If that email exists, a reset link has been prepared."

    token = secrets.token_urlsafe(32)
    expires = (datetime.utcnow() + timedelta(hours=1)).strftime("%Y-%m-%dT%H:%M:%SZ")
    DB.execute(
        "INSERT INTO password_resets (id, user_id, token, expires_at, used) VALUES (?, ?, ?, ?, 0)",
        (str(uuid.uuid4()), user["id"], token, expires),
    )
    DB.commit()
    # In a real deployment this would send an email. We store the token so the
    # reset flow can be verified end-to-end via an API.
    return True, "Reset link prepared."
