"""One browser session layer over the existing administrator and RFID registry.

Opaque, bounded, process-local sessions; no independent credential store.
"""
from collections import OrderedDict
from dataclasses import dataclass
import secrets
from threading import RLock
import time

from flask import g, request
from Interfata.access import access_connection_allowed
from core.management import CARETAKER_USERNAMES
from core.residents import Resident

COOKIE_NAME = 'hearth_session'
ADMIN_TTL = 3600
RESIDENT_TTL = 900


@dataclass(frozen=True)
class Identity:
    scope: str
    resident: Resident | None = None


class SessionStore:
    def __init__(self, *, clock=time.monotonic, max_sessions=64):
        self.clock = clock
        self.max_sessions = max_sessions
        self._lock = RLock()
        self._sessions = OrderedDict()

    def create(self, identity, client):
        token = secrets.token_urlsafe(32)
        ttl = ADMIN_TTL if identity.scope == 'admin' else RESIDENT_TTL
        with self._lock:
            now = self.clock()
            for key, entry in list(self._sessions.items()):
                if entry[1] <= now:
                    del self._sessions[key]
            self._sessions[token] = (identity, now + ttl, client)
            while len(self._sessions) > self.max_sessions:
                self._sessions.popitem(last=False)
        return token, ttl

    def valid(self, token, manager, client):
        if not token:
            return None
        with self._lock:
            entry = self._sessions.get(token)
            if entry is None:
                return None
            identity, expiry, original_client = entry
            if expiry <= self.clock():
                self._sessions.pop(token, None)
                return None
        if client != original_client:
            return None
        if not access_connection_allowed():
            return None
        if identity.scope == 'admin':
            return identity
        resident = identity.resident
        record = manager.card_credentials(resident.card_id)
        if not record or record['pin_hash'] != resident.credential_hash:
            self.revoke(token)
            return None
        return Identity('resident', Resident(record['id'], record['label'], record['role'], record['pin_hash']))

    def revoke(self, token):
        with self._lock:
            self._sessions.pop(token, None)

    def revoke_resident(self, card_id):
        with self._lock:
            for token, (identity, _, _) in list(self._sessions.items()):
                if identity.resident and identity.resident.card_id == card_id:
                    del self._sessions[token]


def client_key():
    return str(request.remote_addr) + '|' + request.user_agent.string[:256]


def authenticate(manager, username, password, *, fresh=False):
    if not access_connection_allowed():
        return 'invalid', None
    if username in CARETAKER_USERNAMES:
        outcome = manager.authenticate(username, password)
        return outcome, Identity('admin') if outcome == 'ok' else None
    outcome, resident = manager.residents.authenticate(username, password, client_key(), fresh=fresh)
    return outcome, Identity('resident', resident) if outcome == 'ok' else None


def resolve_identity(manager, sessions, *, scope=None):
    """Use a valid browser session or the native Basic fallback; never mix roles."""
    key = 'identity_' + (scope or 'any')
    if key in g:
        return getattr(g, key)
    identity = sessions.valid(request.cookies.get(COOKIE_NAME), manager, client_key())
    if identity is not None and (scope is None or identity.scope == scope):
        result = ('ok', identity)
    else:
        credentials = request.authorization
        if not credentials or credentials.type != 'basic' or not credentials.username:
            result = ('invalid', None)
        elif scope == 'admin' and credentials.username not in CARETAKER_USERNAMES:
            result = ('invalid', None)
        elif scope == 'resident' and credentials.username in CARETAKER_USERNAMES:
            result = ('invalid', None)
        else:
            result = authenticate(manager, credentials.username, credentials.password)
    setattr(g, key, result)
    if result[1] is not None:
        g.identity = result[1]
    return result
