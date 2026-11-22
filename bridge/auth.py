"""Simple role login for the office (M5).

Two shared access codes configured in bridge/.env:
    BOS_ACCESS_CODE   -> role "bos"   (may sign/decide at the Approval Gate, edit triggers, manage API secrets)
    STAFF_ACCESS_CODE -> role "staf"  (may upload data, start campaigns, chat, scan; cannot decide)
If neither is set, auth is OFF (local dev) and every request acts as an anonymous Bos — the bridge logs a warning.

Sessions are random tokens in an HttpOnly, SameSite=Strict cookie, kept in memory with a 12 h expiry
(a bridge restart logs everyone out, by design). Failed logins are rate-limited per client address.
"""
from __future__ import annotations

import hmac
import secrets
import time
from dataclasses import dataclass

SESSION_COOKIE = "lng_session"
SESSION_TTL = 12 * 3600
MAX_FAILS = 5
FAIL_WINDOW = 60


@dataclass
class User:
    name: str
    role: str  # "bos" | "staf"

    @property
    def is_bos(self) -> bool:
        return self.role == "bos"


DEV_USER = User(name="Bos", role="bos")


class AuthError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status


class Auth:
    def __init__(self, bos_code: str = "", staff_code: str = ""):
        self.codes = {"bos": bos_code.strip(), "staf": staff_code.strip()}
        self.enabled = any(self.codes.values())
        self._sessions: dict[str, tuple[User, float]] = {}
        self._fails: dict[str, list[float]] = {}

    def login(self, name: str, code: str, client: str) -> tuple[str, User]:
        now = time.time()
        fails = [t for t in self._fails.get(client, []) if now - t < FAIL_WINDOW]
        if len(fails) >= MAX_FAILS:
            raise AuthError(429, "terlalu banyak percobaan — tunggu 1 menit")
        name = (name or "").strip()[:60]
        if not name:
            raise AuthError(422, "nama wajib diisi")
        role = next((r for r, c in self.codes.items() if c and hmac.compare_digest(c, code or "")), None)
        if role is None:
            self._fails[client] = fails + [now]
            raise AuthError(401, "kode akses salah")
        self._fails.pop(client, None)
        token = secrets.token_urlsafe(32)
        user = User(name=name, role=role)
        self._sessions[token] = (user, now + SESSION_TTL)
        return token, user

    def logout(self, token: str | None) -> None:
        if token:
            self._sessions.pop(token, None)

    def user_for(self, token: str | None) -> User | None:
        if not self.enabled:
            return DEV_USER
        if not token:
            return None
        hit = self._sessions.get(token)
        if not hit:
            return None
        user, exp = hit
        if exp < time.time():
            self._sessions.pop(token, None)
            return None
        return user
