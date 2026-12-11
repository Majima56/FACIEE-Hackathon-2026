"""Opt-in administration, private local settings and bounded IoT control jobs.

No firmware flashing, relay commands, service changes or direct device access.
RFID identifiers are HMACed before storage and are not login credentials.
"""
from collections import deque
from contextlib import contextmanager
from dataclasses import dataclass
import hashlib
import hmac
import json
import math
import os
from pathlib import Path
import re
import secrets
import sqlite3
import stat
from threading import RLock
import time
import uuid

from werkzeug.security import check_password_hash, generate_password_hash
from core.notifications import notification_settings
from core.residents import ResidentSessions, pin_hash
from core.firmware import CREDENTIALS_NAME, load_credentials
from actions.outputs import FLAGS, LIGHT_ALERT_EVENTS, output_entry, output_settings
from policies.automation import automation_settings
from policies.care import care_settings

CARETAKER_USERNAMES = ('caretaker', 'admin')
ROLES = ('administrator', 'resident')
DEFAULTS = {'temperature_offset': 0.0, 'humidity_offset': 0.0, 'gas_reference': None}
INTERVAL_LIMITS = {'dht_ms': (2000, 60000), 'gas_ms': (100, 60000), 'telemetry_ms': (2000, 60000)}


def intervals(values):
    result = {}
    for key, (low, high) in INTERVAL_LIMITS.items():
        value = values.get(key)
        if isinstance(value, str) and re.fullmatch(r'[0-9]{1,5}', value):
            value = int(value)
        if type(value) is not int or not low <= value <= high:
            raise ValueError(f'{key} must be between {low} and {high} ms')
        result[key] = value
    return result


def private_file(path):
    info = path.lstat()
    if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid()
            or stat.S_IMODE(info.st_mode) & 0o077):
        raise ValueError('Management files must be owned by this account and private (0600)')


@dataclass(frozen=True)
class ManagementConfig:
    path: Path
    password_hash: str
    secret: bytes

    @property
    def csrf(self):
        return hmac.new(self.secret, b'management-form-v1', hashlib.sha256).hexdigest()

    @classmethod
    def initialize(cls, path, password):
        path = Path(path).expanduser().absolute()
        if path.suffix != '.json':
            raise ValueError('Choose a management configuration filename ending in .json')
        if not 12 <= len(password) <= 256:
            raise ValueError('Use an administrator password of 12–256 characters')
        path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        if path.parent.stat().st_mode & 0o077:
            raise ValueError('Choose a private management directory (0700)')
        content = {'password_hash': generate_password_hash(password, method='pbkdf2:sha256:600000'),
                   'secret': secrets.token_hex(32)}
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, 'w') as stream:
            json.dump(content, stream)
            stream.write('\n')
        return path

    @classmethod
    def load(cls, path):
        path = Path(path).expanduser().absolute()
        if path.suffix != '.json':
            raise ValueError('Choose a management configuration filename ending in .json')
        private_file(path)
        if path.parent.stat().st_mode & 0o077:
            raise ValueError('Management directory must be private (0700)')
        data = json.loads(path.read_text())
        if (not isinstance(data.get('password_hash'), str)
                or not data['password_hash'].startswith('pbkdf2:sha256:600000$')
                or not re.fullmatch(r'[0-9a-f]{64}', data.get('secret', ''))):
            raise ValueError('Invalid management configuration')
        return cls(path, data['password_hash'], bytes.fromhex(data['secret']))


class Management:
    def __init__(self, state, config, *, clock=time.monotonic):
        self.state, self.config, self.clock = state, config, clock
        self.home = None
        self.notifier = None
        self.outputs = None        # actions.outputs.OutputController, set by the runtime
        self._lock = RLock()
        self._failures = deque(maxlen=10)
        self._job = None
        self._operation = {'status': 'idle', 'kind': None}
        self._outcome = 'No device checks have completed.'
        self._firmware = None
        self._rfid_enrollment_supported = False
        self._observed = None
        self._enrollment = None
        self._enrollment_message = 'No enrollment is active.'
        self._enrolled_card_id = None
        self._last_scan = None
        self._last_scan_role = self._last_scan_at = None
        self._handshake = False
        self._restored = False
        self.path = config.path.with_suffix('.sqlite3')
        try:
            fd = os.open(self.path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        except FileExistsError:
            private_file(self.path)
        else:
            os.close(fd)
        with self._db() as db:
            db.execute('CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL)')
            db.execute('CREATE TABLE IF NOT EXISTS cards (id INTEGER PRIMARY KEY, fingerprint TEXT UNIQUE NOT NULL, label TEXT NOT NULL, role TEXT NOT NULL CHECK(role IN (\'administrator\', \'resident\')))')
            if 'pin_hash' not in {row[1] for row in db.execute('PRAGMA table_info(cards)')}:
                db.execute('ALTER TABLE cards ADD COLUMN pin_hash TEXT')
        self.residents = ResidentSessions(config.secret, self.card_credentials, clock=clock)
        self.state.set_calibration(self.settings())
        self._desired = self._load_desired()
        self._notifications = notification_settings(self._stored('notifications'))

    def _stored(self, key):
        with self._db() as db:
            row = db.execute('SELECT value FROM settings WHERE key = ?', (key,)).fetchone()
        return json.loads(row[0]) if row else None

    def automation_settings(self):
        """Validated thermostat, lights and gesture settings (defaults if never saved)."""
        return automation_settings(self._stored('automation'))

    def save_automation(self, form):
        value = automation_settings(form, form=True)
        with self._lock, self._db() as db:
            db.execute('INSERT OR REPLACE INTO settings VALUES (?, ?)', ('automation', json.dumps(value, allow_nan=False)))
        if self.home is not None:
            self.home.configure(value)
        return value

    def _save(self, key, value):
        with self._lock, self._db() as db:
            db.execute('INSERT OR REPLACE INTO settings VALUES (?, ?)', (key, json.dumps(value, allow_nan=False)))

    def care_settings(self):
        """Caretaker alert rules (defaults if never saved or if the stored copy is invalid)."""
        try:
            return care_settings(self._stored('care'))
        except ValueError:
            return care_settings()

    def save_care(self, form):
        value = care_settings(form, form=True)
        self._save('care', value)
        if self.home is not None:
            self.home.configure_care(value)
        return value

    def output_settings(self, extra_module=None):
        """Modules, door/light outputs and light alerts. An invalid stored copy disables all outputs."""
        try:
            value = output_settings(self._stored('outputs'))
        except ValueError:
            value = output_settings()
        if extra_module and extra_module not in value['modules'] and len(value['modules']) < 8:
            value['modules'].append(extra_module)
        return value

    def _store_outputs(self, value):
        value = output_settings(value)
        self._save('outputs', value)
        if self.outputs is not None:
            self.outputs.configure(value)
        return value

    def _current_outputs(self):
        return self.outputs.snapshot()['settings'] if self.outputs is not None else self.output_settings()

    def add_module(self, name):
        with self._lock:
            value = self._current_outputs()
            name = str(name or '').strip()
            if name in value['modules']:
                raise ValueError('That module is already listed')
            value['modules'].append(name)
            return self._store_outputs(value)

    def remove_module(self, name):
        with self._lock:
            value = self._current_outputs()
            if name not in value['modules']:
                raise ValueError('Unknown module')
            if any(o['module'] == name for o in value['outputs']):
                raise ValueError('Remove the outputs on this module first')
            value['modules'].remove(name)
            return self._store_outputs(value)

    def save_output(self, form):
        with self._lock:
            value = self._current_outputs()
            raw = {key: form.get(key) for key in ('id', 'name', 'kind', 'module', 'pin', 'enabled', 'open_ms',
                                                    *FLAGS['door'], *FLAGS['light'])}
            entry = output_entry(raw, value['modules'])
            if raw['id'] and not any(o['id'] == entry['id'] for o in value['outputs']):
                raise ValueError('Unknown output')
            others = [o for o in value['outputs'] if o['id'] != entry['id']]
            if len(others) >= 32:
                raise ValueError('At most 32 outputs')
            value['outputs'] = others + [entry]
            return self._store_outputs(value)

    def delete_output(self, identifier):
        with self._lock:
            value = self._current_outputs()
            kept = [o for o in value['outputs'] if o['id'] != identifier]
            if len(kept) == len(value['outputs']):
                raise ValueError('Unknown output')
            value['outputs'] = kept
            return self._store_outputs(value)

    def save_light_alert(self, form):
        with self._lock:
            value = self._current_outputs()
            value['light_alert'] = {'enabled': form.get('enabled') in ('on', 'true', '1'),
                                    'events': [e for e in LIGHT_ALERT_EVENTS if form.get(f'event_{e}') in ('on', 'true', '1')],
                                    'seconds': form.get('seconds')}
            return self._store_outputs(value)

    def test_output(self, identifier, action):
        """Caretaker-initiated test; the caretaker is present and decides (exterior doors included)."""
        if self.outputs is None:
            raise ValueError('Outputs are not available in this mode')
        output = next((o for o in self.outputs.snapshot()['settings']['outputs'] if o['id'] == identifier), None)
        if output is None:
            raise ValueError('Unknown output')
        if not output['enabled']:
            raise ValueError('Enable the output before testing it')
        allowed = {'door': ('open',), 'light': ('on', 'off', 'flash')}[output['kind']]
        if action not in allowed:
            raise ValueError('Unknown output action')
        queued, message = self.outputs.request(output, action, seconds=10 if action == 'flash' else None)
        if not queued:
            raise ValueError(message)

    # Firmware bundles with credentials (D52) ---------------------------------
    @property
    def firmware_credentials_path(self):
        return self.config.path.with_name(CREDENTIALS_NAME)

    def firmware_credentials_status(self):
        """'missing', 'ready' or 'invalid'; never returns or logs the values."""
        try:
            load_credentials(self.firmware_credentials_path)
        except FileNotFoundError:
            return 'missing'
        except (OSError, ValueError):
            return 'invalid'
        return 'ready'

    def firmware_credentials(self, password, target):
        """Re-check the caretaker password, then return the device provisioning.

        Raises ValueError with one of: 'password', 'limited', 'missing', 'invalid'.
        A successful release is recorded in History (without any value).
        """
        result = self.authenticate('admin', password)
        if result != 'ok':
            raise ValueError('limited' if result == 'limited' else 'password')
        try:
            credentials = load_credentials(self.firmware_credentials_path)
        except FileNotFoundError:
            raise ValueError('missing') from None
        except (OSError, ValueError):
            raise ValueError('invalid') from None
        self.state.notify_history(kind='security', key='firmware_credentials', value='downloaded', detail=target)
        return credentials

    def notification_settings(self):
        """Current contact settings, including secrets; never pass to a template."""
        with self._lock:
            return dict(self._notifications, email_to=list(self._notifications['email_to']))

    def save_notifications(self, form):
        with self._lock:
            value = notification_settings(form, existing=self._notifications, form=True)
            with self._db() as db:
                db.execute('INSERT OR REPLACE INTO settings VALUES (?, ?)', ('notifications', json.dumps(value)))
            self._notifications = value
        return value

    def contacts_configured(self):
        settings = self.notification_settings()
        return bool(self.notifier is not None and (settings['webhook_url'] or settings['email_enabled']))

    def emergency_message(self):
        return ('Emergency alert recorded and queued for the configured contacts.' if self.contacts_configured() else
                'Emergency alert recorded, but no webhook or e-mail contact is configured. Ask for help another way.')

    def test_notification(self):
        settings = self.notification_settings()
        if not settings['webhook_url'] and not settings['email_enabled']:
            raise ValueError('Configure a webhook URL or e-mail first')
        if self.notifier is None or not self.notifier.is_alive():
            raise ValueError('The notification worker is not running; start the integrated application')
        if not self.notifier.test():
            raise ValueError('The notification queue is full; retry shortly')

    def _load_desired(self):
        with self._db() as db:
            row = db.execute("SELECT value FROM settings WHERE key = 'sampling'").fetchone()
        return intervals(json.loads(row[0])) if row else None

    def load_home_state(self):
        with self._db() as db:
            row = db.execute("SELECT value FROM settings WHERE key = 'home_state'").fetchone()
        result = json.loads(row[0]) if row else {'security': 'disarmed', 'gas_latched': False}
        if result.get('security') not in ('disarmed', 'arming', 'armed', 'alarm') or type(result.get('gas_latched')) is not bool:
            raise ValueError('Invalid saved household policy state')
        return result

    def save_home_state(self, value):
        with self._lock, self._db() as db:
            db.execute('INSERT OR REPLACE INTO settings VALUES (?, ?)', ('home_state', json.dumps(value, allow_nan=False)))

    def request_household_action(self, operation):
        if self.home is None:
            raise ValueError('The household policy engine is not configured')
        if self.state.source == 'disabled' and operation != 'emergency':
            raise ValueError('Start a sensor source to run the household policy worker')
        self.home.request(operation, role='administrator', verified=True)

    def card_credentials(self, card_id):
        with self._db() as db:
            row = db.execute('SELECT id, label, role, pin_hash FROM cards WHERE id = ?', (card_id,)).fetchone()
        return dict(zip(('id', 'label', 'role', 'pin_hash'), row)) if row else None

    def set_card_pin(self, card_id, pin):
        hashed = pin_hash(pin)
        with self._lock, self._db() as db:
            if db.execute('UPDATE cards SET pin_hash = ? WHERE id = ?', (hashed, card_id)).rowcount != 1:
                raise ValueError('Card entry no longer exists')
        self.residents.revoke(card_id)

    def _finish(self, status, message):
        self._operation['status'] = status
        self._outcome = message
        self._job = None

    @contextmanager
    def _db(self):
        connection = sqlite3.connect(self.path, timeout=2)
        try:
            with connection:
                yield connection
        finally:
            connection.close()

    def authenticate(self, username, password):
        with self._lock:
            now = self.clock()
            while self._failures and self._failures[0] <= now - 60:
                self._failures.popleft()
            if len(self._failures) >= 10:
                return 'limited'
            if (username in CARETAKER_USERNAMES and isinstance(password, str) and len(password) <= 256
                    and check_password_hash(self.config.password_hash, password)):
                return 'ok'
            self._failures.append(now)
            return 'invalid'

    def settings(self):
        with self._db() as db:
            rows = dict(db.execute('SELECT key, value FROM settings'))
        return {key: json.loads(rows[key]) if key in rows else value for key, value in DEFAULTS.items()}

    def save_calibration(self, values):
        result = {}
        for key, low, high in (('temperature_offset', -10, 10), ('humidity_offset', -20, 20)):
            try:
                value = float(values.get(key, ''))
            except (TypeError, ValueError):
                raise ValueError('Enter numeric temperature and humidity corrections') from None
            if not math.isfinite(value) or not low <= value <= high:
                raise ValueError(f'{key} must be between {low} and {high}')
            result[key] = value
        raw = values.get('gas_reference', '')
        if raw in ('', None):
            result['gas_reference'] = None
        elif isinstance(raw, str) and re.fullmatch(r'[0-9]{1,4}', raw) and int(raw) <= 1023:
            result['gas_reference'] = int(raw)
        else:
            raise ValueError('Gas reference must be blank or an ADC value from 0 to 1023')
        with self._lock, self._db() as db:
            db.executemany('INSERT OR REPLACE INTO settings VALUES (?, ?)',
                           [(k, json.dumps(v, allow_nan=False)) for k, v in result.items()])
            self.state.set_calibration(result)

    def _ready(self, snapshot=None):
        if snapshot is None:
            snapshot = self.state.snapshot()
        return (snapshot['sensor_source'] == 'iot' and not snapshot['demo']
                and snapshot['link']['status'] in ('current', 'waiting'))

    def _expire(self):
        now = self.clock()
        if self._job and now >= self._job['deadline']:
            if self._job['command'] == 'ENROLL':
                if self._job['sent']:
                    if self._enrollment:
                        self._enrollment['phase'] = 'uncertain'
                    self._enrollment_message = 'Reader arming is unconfirmed. A tagged scan may still finish enrollment, or cancel and check the connection.'
                else:
                    self._enrollment = None
                    self._enrollment_message = 'Reader arming expired before it was sent.'
            if self._job['sent']:
                self._finish('timed_out', 'No matching device response. Outcome is unconfirmed; no automatic retry.')
            else:
                self._finish('not_sent', 'Request expired before the worker sent it. No device change was attempted.')
        if self._enrollment and now >= self._enrollment['deadline']:
            self._enrollment = None
            self._enrollment_message = 'Enrollment expired without a new card scan.'

    def check_device(self):
        self._queue('INFO')

    def set_intervals(self, values):
        requested = intervals(values)
        with self._lock:
            if self._firmware != 'iot-2':
                raise ValueError('Check the device first; interval changes require iot-2 sensor firmware')
            self._queue('PARAMS {dht_ms} {gas_ms} {telemetry_ms}'.format(**requested), requested)

    def _queue(self, command, requested=None, *, restoring=False):
        with self._lock:
            self._expire()
            if not self._ready():
                raise ValueError('A connected IoT acquisition worker is required')
            if self._job:
                raise ValueError('A device request is already pending')
            now = self.clock()
            self._job = {'id': uuid.uuid4().hex, 'command': command, 'requested': requested,
                         'created': now, 'deadline': now + 15, 'sent': False, 'restoring': restoring}
            self._operation = {'status': 'queued', 'kind': 'enrollment' if command == 'ENROLL' else 'sampling' if requested else 'check',
                               'restoring': restoring}
            if command == 'INFO':
                self._handshake = True
            self._outcome = 'Queued for the background IoT worker.'

    def next_command(self):
        with self._lock:
            self._expire()
            if self._job and not self._job['sent']:
                self._job['sent'] = True
                self._operation['status'] = 'sending'
                return self._job['command'], self._job['id']
        return None

    def delivery(self, command_id, result):
        with self._lock:
            if not self._job or self._job['id'] != command_id:
                return
            if result.get('ok') is True:
                self._operation['status'] = 'broker_accepted'
                self._outcome = 'Broker accepted request; waiting for confirmation from the Arduino.'
            else:
                not_sent = result.get('delivery') == 'not_sent'
                if self._job['command'] == 'ENROLL':
                    if not_sent:
                        self._enrollment = None
                        self._enrollment_message = 'Reader arming was not sent. Check the connection.'
                    else:
                        if self._enrollment:
                            self._enrollment['phase'] = 'uncertain'
                        self._enrollment_message = 'Reader arming is unconfirmed. A tagged scan may still complete enrollment; otherwise cancel and check the connection.'
                self._finish('not_sent' if not_sent else 'unknown',
                             'Request was not sent.' if not_sent else
                             'Delivery is uncertain. No automatic retry; check device state.')

    def reset_session(self, *, telemetry_lost=False):
        with self._lock:
            self._firmware = self._observed = self._last_scan = None
            self._rfid_enrollment_supported = False
            self._last_scan_role = self._last_scan_at = None
            self.residents.clear_recent()
            self._handshake = False
            if not telemetry_lost:
                self._restored = False
            cause = 'Arduino measurements stopped' if telemetry_lost else 'IoT session changed'
            if self._job:
                self._finish('interrupted', f'{cause}; pending request is unconfirmed and will not be replayed.')
            else:
                self._operation = {'status': 'idle', 'kind': None}
                self._outcome = ('Waiting for live measurements to check device capabilities again.' if telemetry_lost
                                 else 'Waiting for a fresh device capability check.')
            if self._enrollment:
                self._enrollment_message = ('Enrollment canceled because Arduino measurements stopped.' if telemetry_lost
                                            else 'Enrollment canceled because the IoT session changed.')
                self._enrollment = None
            if not telemetry_lost:
                self.state.set_sample_intervals(2000, 1000, 2000)

    def consume(self, event, age, *, packet_age=None):
        with self._lock:
            self._expire()
            received = self.clock() - age
            if self._job and event.get('id') == self._job['id'] and received >= self._job['created']:
                if event.get('type') == 'error':
                    if self._job['command'] == 'ENROLL':
                        self._enrollment = None
                        self._enrollment_message = 'The Arduino rejected enrollment arming.'
                    self._finish('rejected', 'Arduino rejected the request.')
                elif (self._job['command'] == 'ENROLL' and event.get('type') == 'ack'
                      and event.get('cmd') == 'ENROLL'):
                    if self._enrollment and self._enrollment['id'] == self._job['id']:
                        self._enrollment['phase'] = 'armed'
                        self._enrollment_message = 'Reader armed. Scan the new card before the enrollment window closes.'
                    self._finish('confirmed', 'Arduino confirmed that its RFID reader is armed for enrollment.')
                elif event.get('type') == 'info' and self._job['command'] != 'ENROLL':
                    try:
                        observed = intervals(event)
                        firmware = event.get('fw')
                        if firmware not in ('iot-1', 'iot-2'):
                            raise ValueError('Unknown firmware')
                        if self._job['requested'] and firmware != 'iot-2':
                            raise ValueError('Parameter capability changed')
                        if self._job['requested'] and observed != self._job['requested']:
                            raise ValueError('Mismatched parameters')
                    except ValueError:
                        self._finish('mismatch', 'Device reply did not confirm the requested firmware/parameters.')
                    else:
                        requested = self._job['requested']
                        restoring = self._job['restoring']
                        self._firmware, self._observed = firmware, observed
                        self._rfid_enrollment_supported = (type(event.get('rfid_enrollment')) is int
                                                           and event['rfid_enrollment'] == 1)
                        self.state.set_sample_intervals(observed['dht_ms'], observed['gas_ms'], observed['telemetry_ms'])
                        if requested and not restoring:
                            # Save only device-confirmed user intent, never a speculative publish.
                            try:
                                with self._db() as db:
                                    db.execute('INSERT OR REPLACE INTO settings VALUES (?, ?)',
                                               ('sampling', json.dumps(requested)))
                            except sqlite3.Error:
                                self._finish('confirmed_unsaved', 'Arduino applied settings, but saving them on the Pi failed. Check storage before restarting.')
                                return
                            self._desired = dict(requested)
                        self._finish('confirmed', 'Saved sampling settings restored and confirmed.' if restoring else
                                     'Device confirmed its firmware and sampling intervals.')
                        if not requested and not self._restored:
                            self._restored = True
                            if firmware == 'iot-2' and self._desired and observed != self._desired:
                                self._queue('PARAMS {dht_ms} {gas_ms} {telemetry_ms}'.format(**self._desired),
                                            dict(self._desired), restoring=True)
            if event.get('type') == 'rfid' and age <= 2:
                uid = event.get('uid')
                if not isinstance(uid, str) or not re.fullmatch(r'(?:[0-9A-Fa-f]{2}){4,10}', uid):
                    return
                fingerprint = hmac.new(self.config.secret, uid.upper().encode(), hashlib.sha256).hexdigest()
                inserted_id = None
                with self._db() as db:
                    card = db.execute('SELECT id, label, role FROM cards WHERE fingerprint = ?', (fingerprint,)).fetchone()
                    self._last_scan = card[1] if card else 'Unregistered card'
                    self._last_scan_role = card[2] if card else None
                    self._last_scan_at = received
                    if card and not event.get('enrollment_id'):
                        self.residents.observe(card[0], received)
                        if self.home is not None:
                            # Only interior doors marked "card" react; never exterior doors.
                            self.home.card_scanned()
                    if (self._enrollment and received >= self._enrollment['started']
                            and event.get('enrollment_id') == self._enrollment['id']):
                        enrollment = self._enrollment
                        self._enrollment = None
                        if self._job and self._job['id'] == enrollment['id']:
                            self._finish('confirmed', 'The tagged card scan confirms that the reader was armed.')
                        elif self._job is None:
                            self._operation = {'status': 'confirmed', 'kind': 'enrollment', 'restoring': False}
                            self._outcome = 'The tagged card scan confirms that the reader was armed.'
                        if card:
                            self._enrollment_message = 'This card is already enrolled.'
                            self._enrolled_card_id = card[0]
                        else:
                            if db.execute('SELECT COUNT(*) FROM cards').fetchone()[0] >= 256:
                                self._enrollment_message = 'Card limit reached (256). Delete an unused entry first.'
                            else:
                                self._enrollment_message = 'The reader confirmed the scan, but the card was not saved.'
                                inserted_id = db.execute(
                                    'INSERT INTO cards(fingerprint, label, role) VALUES (?, ?, ?)',
                                    (fingerprint, enrollment['label'], enrollment['role'])).lastrowid
                if inserted_id is not None:
                    # The transaction has committed. Only now link the record for PIN setup.
                    self._enrolled_card_id = inserted_id
                    self._last_scan = enrollment['label']
                    self._last_scan_role = enrollment['role']
                    self._enrollment_message = 'New card enrolled.'
            # Identify compatible firmware automatically once fresh telemetry exists.
            if (not self._handshake and not self._job and event.get('type') == 'gas'
                    and (age if packet_age is None else packet_age) <= 2 and self._ready()):
                self._handshake = True
                self._queue('INFO')

    def enroll(self, label, role):
        label = self._label(label)
        self._role(role)
        with self._lock:
            if not self._ready() or self.state.snapshot()['sensors']['gas_raw']['status'] != 'current':
                raise ValueError('Fresh sensor telemetry is required before card enrollment')
            if not self._rfid_enrollment_supported:
                raise ValueError('Check the device and install firmware supporting correlated RFID enrollment')
            self._expire()
            if self._enrollment:
                raise ValueError('Enrollment is already active; cancel it first')
            now = self.clock()
            self._queue('ENROLL')
            self._enrollment = {'label': label, 'role': role, 'started': now, 'deadline': now + 60,
                                'id': self._job['id'], 'phase': 'arming'}
            self._enrolled_card_id = None
            self._enrollment_message = 'Arming the Arduino reader. Wait for confirmation before scanning the new card.'

    def cancel_enrollment(self):
        with self._lock:
            if self._job and self._job['command'] == 'ENROLL':
                self._finish('canceled', 'Enrollment request canceled; a late response will be ignored.')
            self._enrollment = None
            self._enrolled_card_id = None
            self._enrollment_message = 'Enrollment canceled.'

    @staticmethod
    def _label(label):
        if not isinstance(label, str) or not 1 <= len(label.strip()) <= 64 or not label.isprintable():
            raise ValueError('Card label must contain 1–64 printable characters')
        return label.strip()

    @staticmethod
    def _role(role):
        if role not in ROLES:
            raise ValueError('Role must be caretaker or resident')

    def update_card(self, card_id, label, role):
        label = self._label(label)
        self._role(role)
        with self._lock, self._db() as db:
            if db.execute('UPDATE cards SET label = ?, role = ? WHERE id = ?', (label, role, card_id)).rowcount != 1:
                raise ValueError('Card entry no longer exists')

    def delete_card(self, card_id):
        with self._lock:
            with self._db() as db:
                if db.execute('DELETE FROM cards WHERE id = ?', (card_id,)).rowcount != 1:
                    raise ValueError('Card entry no longer exists')
            if self._enrolled_card_id == card_id:
                self._enrolled_card_id = None
                self._enrollment_message = 'Card registration deleted.'
        self.residents.revoke(card_id)

    def _enrollment_status(self, snapshot):
        return {'can_enroll': (self._ready(snapshot) and self._rfid_enrollment_supported
                               and snapshot['sensors']['gas_raw']['status'] == 'current'
                               and not self._enrollment and not self._job),
                'enrollment_active': self._enrollment is not None,
                'enrollment_phase': self._enrollment['phase'] if self._enrollment else None,
                'enrollment_message': self._enrollment_message,
                'enrolled_card_id': self._enrolled_card_id}

    def snapshot(self):
        with self._lock, self._db() as db:
            self._expire()
            snapshot = self.state.snapshot()
            ready = self._ready(snapshot)
            cards = [dict(id=row[0], label=row[1], role=row[2], pin_configured=row[3] is not None) for row in
                     db.execute('SELECT id, label, role, pin_hash FROM cards ORDER BY id')]
            return {'settings': self.settings(), 'cards': cards, 'firmware': self._firmware,
                    'can_check': ready and self._job is None,
                    'can_configure': ready and self._firmware == 'iot-2' and self._job is None,
                    **self._enrollment_status(snapshot),
                    'enrollment_supported': self._rfid_enrollment_supported,
                    'desired': dict(self._desired) if self._desired else None,
                    'operation': dict(self._operation),
                    'observed': dict(self._observed) if self._observed else None, 'outcome': self._outcome,
                    'pending': self._job is not None,
                    'last_scan_age': None if self._last_scan_at is None else round(max(0, self.clock() - self._last_scan_at), 1),
                    'last_scan': self._last_scan,
                    'last_scan_role': self._last_scan_role}

    def system_snapshot(self, snapshot=None):
        """Readiness and caretaker workflow status from RAM, without raw identifiers."""
        with self._lock:
            self._expire()
            if snapshot is None:
                snapshot = self.state.snapshot()
            return {'configured': True, 'firmware': self._firmware, 'pending': self._job is not None,
                    'operation_status': self._operation['status'],
                    'can_check': self._job is None and self._ready(snapshot), 'outcome': self._outcome,
                    **self._enrollment_status(snapshot)}
