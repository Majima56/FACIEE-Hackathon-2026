"""Card-plus-PIN console authentication, independent of household decisions.

Only opaque registry IDs are retained for recent scans; no UID is kept here.
"""
from collections import deque, OrderedDict
from dataclasses import dataclass
import hashlib
import hmac
import re
from threading import RLock
import time

from werkzeug.security import check_password_hash, generate_password_hash


def pin_hash(pin):
    if not isinstance(pin, str) or not re.fullmatch(r'[0-9]{6,12}', pin):
        raise ValueError('Use a resident PIN of 6–12 digits')
    return generate_password_hash(pin, method='pbkdf2:sha256:600000')


@dataclass(frozen=True)
class Resident:
    card_id: int
    label: str
    role: str
    credential_hash: str


class ResidentSessions:
    def __init__(self, secret, lookup, *, clock=time.monotonic):
        self.secret, self.lookup, self.clock = secret, lookup, clock
        self._lock = RLock()
        self._scans = {}
        self._sessions = OrderedDict()
        self._failures = deque(maxlen=10)

    def observe(self, card_id, received_at):
        with self._lock:
            self._scans[card_id] = received_at
            if len(self._scans) > 256:
                del self._scans[min(self._scans, key=self._scans.get)]

    def clear_recent(self):
        with self._lock:
            self._scans.clear()

    def _key(self, username, pin, client):
        return hmac.new(self.secret, f'resident:{username}:{pin}:{client}'.encode(), hashlib.sha256).hexdigest()

    def authenticate(self, username, pin, client, *, fresh=False):
        with self._lock:
            now = self.clock()
            while self._failures and self._failures[0] <= now - 60:
                self._failures.popleft()
            if len(self._failures) >= 10:
                return 'limited', None
            match = re.fullmatch(r'card-([1-9][0-9]{0,9})', username or '')
            record = self.lookup(int(match[1])) if match else None
            if not record or not record['pin_hash'] or not isinstance(pin, str) or not re.fullmatch(r'[0-9]{6,12}', pin):
                self._failures.append(now)
                return 'invalid', None
            key = self._key(username, pin, client)
            session = self._sessions.get(key)
            valid_session = session and session['until'] > now and session['hash'] == record['pin_hash']
            if fresh or not valid_session:
                observed = self._scans.get(record['id'])
                if observed is None or not 0 <= now - observed <= 60:
                    return 'scan_required', None
                if not check_password_hash(record['pin_hash'], pin):
                    self._failures.append(now)
                    return 'invalid', None
                self._scans.pop(record['id'], None)
                self._sessions[key] = {'until': now + 900, 'hash': record['pin_hash'], 'id': record['id']}
                self._sessions.move_to_end(key)
                while len(self._sessions) > 64:
                    self._sessions.popitem(last=False)
            return 'ok', Resident(record['id'], record['label'], record['role'], record['pin_hash'])

    def revoke(self, card_id):
        with self._lock:
            self._scans.pop(card_id, None)
            for key in [key for key, value in self._sessions.items() if value['id'] == card_id]:
                del self._sessions[key]

    def csrf(self, resident):
        return hmac.new(self.secret, f'console-form:{resident.card_id}:{resident.credential_hash}'.encode(), hashlib.sha256).hexdigest()
