"""Operator authentication for the configured dashboard.

Two credentials, two scopes, per the user's process:
- PIN (operator name + PIN) starts a session valid from anywhere — used from
  the laptop/remote browser.
- RFID card starts a session valid only from loopback (the Pi touchscreen);
  the card is matched by HMAC fingerprint, never by raw UID.

Sessions are random in-memory tokens handed out in an HttpOnly cookie; the
store is per-process, so a restart ends all sessions. A sliding-window failure
limiter bounds guessing of either credential. The limiter is in-process only
— a restart clears it — which bounds without eliminating brute-force risk and
is recorded in Security.md.
"""

import hmac
import secrets
import time
from collections import deque
from threading import Lock

from Interfata.setup import SetupStore

REALM = "Hearth"
COOKIE_NAME = "hearth_session"
SESSION_TTL = 8 * 3600  # seconds


def is_loopback(remote_addr):
    return remote_addr in ("::1", "127.0.0.1") or (remote_addr or "").startswith("127.")


def credentials_valid(record, username, password):
    """True only when the submitted name and PIN both match the record."""
    if record is None:
        return False
    submitted_name = (username or "").strip().casefold().encode("utf-8")
    stored_name = str(record["name"]).strip().casefold().encode("utf-8")
    if not hmac.compare_digest(submitted_name, stored_name):
        return False
    return SetupStore.verify_pin_hash(password or "", record["pin_hash"])


def card_fingerprint_valid(record, fingerprint):
    """True when the scanned card's fingerprint matches the registered one."""
    if record is None or not fingerprint:
        return False
    stored = record.get("card_hmac")
    if not stored:
        return False
    return hmac.compare_digest(fingerprint.encode("ascii"), stored.encode("ascii"))


class FailureLimiter:
    """Sliding-window lockout over failed logins; injectable clock for tests."""

    def __init__(self, max_failures=10, window_seconds=300, clock=time.monotonic):
        self.max_failures = max_failures
        self.window_seconds = window_seconds
        self._clock = clock
        self._failures = deque()

    def _prune(self):
        now = self._clock()
        while self._failures and now - self._failures[0] >= self.window_seconds:
            self._failures.popleft()

    def blocked(self):
        self._prune()
        return len(self._failures) >= self.max_failures

    def retry_after(self):
        self._prune()
        if not self._failures:
            return 0
        return max(1, int(self.window_seconds - (self._clock() - self._failures[0])))

    def record_failure(self):
        self._failures.append(self._clock())

    def record_success(self):
        self._failures.clear()


class SessionStore:
    """In-memory bearer sessions: token -> (scope, expiry). Restart clears all."""

    def __init__(self, ttl_seconds=SESSION_TTL, clock=time.monotonic):
        self.ttl = ttl_seconds
        self._clock = clock
        self._sessions = {}
        self._lock = Lock()

    def _prune(self, now):
        for token in [t for t, (_, exp) in self._sessions.items() if exp <= now]:
            del self._sessions[token]

    def create(self, scope):
        if scope not in ("pin", "card"):
            raise ValueError("Unknown session scope")
        token = secrets.token_urlsafe(32)
        with self._lock:
            now = self._clock()
            self._prune(now)
            self._sessions[token] = (scope, now + self.ttl)
        return token

    def valid(self, token):
        """Return the session scope for a live token, else None."""
        if not token:
            return None
        with self._lock:
            entry = self._sessions.get(token)
            if entry is None:
                return None
            scope, exp = entry
            if exp <= self._clock():
                del self._sessions[token]
                return None
            return scope

    def revoke(self, token):
        with self._lock:
            self._sessions.pop(token, None)
