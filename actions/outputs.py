"""Configured door and light outputs on one or more Arduino modules.

Policies decide; this controller turns a decision into an explicit firmware
command (`OUT <pin> <0|1>` or `PULSE <pin> <on> <off> <count>`) for the module the
output is wired to. Each IoT worker collects only its own module's commands, so
more modules need only more workers. Nothing is sent unless the caretaker
configured and enabled the output, and the module's firmware advertised that pin
in its INFO reply during the current session. Commands are never retried; the
outcome shown is the Arduino's correlated reply (or its absence).

Settings (stored by Management under `outputs`):

    {'modules': ['esp8266-01'],
     'outputs': [{'id', 'name', 'kind': 'door' | 'light', 'module', 'pin', 'enabled',
                  # doors
                  'interior', 'open_ms', 'console', 'card', 'motion',
                  # lights
                  'automatic', 'alert'}],
     'light_alert': {'enabled', 'events': [...], 'seconds'}}
"""
from collections import deque
import re
from threading import RLock
import time
import uuid

MODULE_PATTERN = r'[A-Za-z0-9_-]{1,48}'
DEFAULT_PINS = (4, 22, 23, 24, 25, 26, 27, 28, 29)   # firmware allowlist (arduinocode.ino)
MAX_OUTPUTS = 32
MAX_MODULES = 8
EXPIRY = 15
FLASH_HALF_PERIOD_MS = 500        # 1 Hz: well under the 3 Hz photosensitivity guideline
LIGHT_ALERT_EVENTS = ('intrusion_alert', 'gas_alert', 'emergency_help', 'possible_fall',
                      'unconscious', 'seizure', 'stroke_signs', 'late_wake', 'bathroom_overstay',
                      'catatonia')
LIGHT_ALERT_DEFAULTS = {'enabled': False, 'seconds': 60,
                        'events': ['intrusion_alert', 'gas_alert', 'emergency_help', 'possible_fall',
                                   'unconscious', 'seizure', 'stroke_signs']}
FLAGS = {'door': ('interior', 'console', 'card', 'motion'), 'light': ('automatic', 'alert')}


def _bool(value):
    return value in (True, 'on', 'true', '1', 1)


def _module(value):
    if not isinstance(value, str) or not re.fullmatch(MODULE_PATTERN, value.strip()):
        raise ValueError('Module IDs use 1–48 letters, digits, "-" or "_"')
    return value.strip()


def output_entry(raw, modules):
    """Validate one output definition (from a form or storage)."""
    kind = raw.get('kind')
    if kind not in FLAGS:
        raise ValueError('Choose door or light')
    name = str(raw.get('name', '')).strip()
    if not 1 <= len(name) <= 40 or any(ord(c) < 32 for c in name):
        raise ValueError('Output names use 1–40 printable characters')
    module = _module(raw.get('module', ''))
    if module not in modules:
        raise ValueError('Add the module first')
    try:
        pin = int(raw.get('pin'))
    except (TypeError, ValueError):
        raise ValueError('Choose an output pin') from None
    if pin not in DEFAULT_PINS:
        raise ValueError('Choose a pin from the firmware output list')
    identifier = str(raw.get('id') or '').strip() or uuid.uuid4().hex[:8]
    if not re.fullmatch(r'[a-z0-9]{1,16}', identifier):
        raise ValueError('Invalid output entry')
    entry = {'id': identifier, 'name': name, 'kind': kind, 'module': module, 'pin': pin,
             'enabled': _bool(raw.get('enabled'))}
    for flag in FLAGS[kind]:
        entry[flag] = _bool(raw.get(flag))
    if kind == 'door':
        try:
            entry['open_ms'] = int(raw.get('open_ms', 3000))
        except (TypeError, ValueError):
            raise ValueError('Opening pulse must be a whole number of milliseconds') from None
        if not 500 <= entry['open_ms'] <= 10000:
            raise ValueError('Opening pulse must be 500–10000 ms')
        if not entry['interior'] and (entry['card'] or entry['motion']):
            # A card UID alone is not authentication, and motion is not consent.
            raise ValueError('Card-only and motion opening are allowed only for interior doors')
    return entry


def output_settings(value=None):
    """Validated settings with defaults; raises ValueError on stored or submitted errors."""
    value = value if isinstance(value, dict) else {}
    modules = []
    for module in value.get('modules', []):
        module = _module(module)
        if module not in modules:
            modules.append(module)
    if len(modules) > MAX_MODULES:
        raise ValueError('At most eight modules')
    outputs = [output_entry(item, modules) for item in value.get('outputs', [])][:MAX_OUTPUTS]
    if len({(o['module'], o['pin']) for o in outputs}) != len(outputs):
        raise ValueError('Each module pin can drive only one output')
    alert = dict(LIGHT_ALERT_DEFAULTS, **(value.get('light_alert') or {}))
    events = [event for event in alert.get('events', []) if event in LIGHT_ALERT_EVENTS]
    try:
        seconds = int(alert.get('seconds'))
    except (TypeError, ValueError):
        raise ValueError('Flashing time must be a whole number of seconds') from None
    if not 10 <= seconds <= 600:
        raise ValueError('Flashing time must be 10–600 seconds')
    return {'modules': modules, 'outputs': outputs,
            'light_alert': {'enabled': _bool(alert.get('enabled')), 'events': events, 'seconds': seconds}}


class OutputController:
    def __init__(self, settings=None, *, clock=time.monotonic):
        self.clock = clock
        self._lock = RLock()
        self.settings = output_settings(settings)
        self._queue = deque(maxlen=16)
        self._pending = {}
        self._pins = {}            # module -> pins advertised by INFO this session
        self._attached = set()     # modules served by a running IoT worker
        self._status = {}          # output id -> last outcome
        self._lights_on = False    # logical state of automatic lights, restored after flashing
        self._restore_at = None

    # Configuration ------------------------------------------------------
    def configure(self, settings):
        with self._lock:
            self.settings = output_settings(settings)
            known = {o['id'] for o in self.settings['outputs']}
            self._status = {k: v for k, v in self._status.items() if k in known}

    def attach(self, module):
        with self._lock:
            self._attached.add(module)

    def reset(self, module):
        """New IoT session or lost link: capabilities must be learned again; pending is unknown."""
        with self._lock:
            self._pins.pop(module, None)
            for command_id, job in list(self._pending.items()):
                if job['module'] == module:
                    self._set(job, 'unknown', 'Link reset before the Arduino replied; state unknown.')
                    del self._pending[command_id]
            self._queue = deque((j for j in self._queue if j['module'] != module), maxlen=16)

    def pins(self, module):
        with self._lock:
            return tuple(self._pins.get(module, ()))

    # Requests from policies --------------------------------------------
    def select(self, kind, **flags):
        with self._lock:
            return [dict(o) for o in self.settings['outputs'] if o['kind'] == kind and o['enabled']
                    and all(o.get(flag) == want for flag, want in flags.items())]

    def request(self, output, action, *, seconds=None):
        """Queue one command; returns (queued: bool, explanation)."""
        pin = output['pin']
        if action == 'open':
            command = f"PULSE {pin} {output['open_ms']} 0 1"
        elif action in ('on', 'off'):
            command = f"OUT {pin} {1 if action == 'on' else 0}"
        elif action == 'flash':
            count = max(1, min(600, int(seconds * 1000 // (2 * FLASH_HALF_PERIOD_MS))))
            command = f'PULSE {pin} {FLASH_HALF_PERIOD_MS} {FLASH_HALF_PERIOD_MS} {count}'
        else:
            raise ValueError('Unknown output action')
        with self._lock:
            module = output['module']
            if module not in self._attached:
                return self._refuse(output, 'Module is not connected to this application.')
            if pin not in self._pins.get(module, ()):
                return self._refuse(output, 'Firmware has not confirmed this output pin yet (device check pending or older firmware).')
            if len(self._queue) == self._queue.maxlen:
                return self._refuse(output, 'Output command queue is full.')
            now = self.clock()
            job = {'id': uuid.uuid4().hex, 'command': command, 'module': module, 'output': output['id'],
                   'action': action, 'created': now, 'deadline': now + EXPIRY}
            self._queue.append(job)
            self._set(job, 'queued', 'Queued for the Arduino.')
            if action == 'flash' and output.get('automatic'):
                self._restore_at = now + seconds + 1
            return True, 'queued'

    def _refuse(self, output, message):
        self._status[output['id']] = {'state': 'unavailable', 'message': message, 'action': None, 'at': self.clock()}
        return False, message

    def set_lights(self, on):
        """Follow the logical motion-lighting state on lights marked automatic."""
        with self._lock:
            self._lights_on = on
            return [(o, self.request(o, 'on' if on else 'off')) for o in self.select('light', automatic=True)]

    def flash(self, event):
        with self._lock:
            alert = self.settings['light_alert']
            if not alert['enabled'] or event not in alert['events']:
                return []
            return [(o, self.request(o, 'flash', seconds=alert['seconds'])) for o in self.select('light', alert=True)]

    def tick(self):
        with self._lock:
            now = self.clock()
            for job in [j for j in self._queue if now > j['deadline']]:
                self._queue.remove(job)
                self._set(job, 'not_sent', 'Expired before it could be sent; nothing was switched.')
            for command_id, job in list(self._pending.items()):
                if now > job['deadline']:
                    self._set(job, 'timed_out', 'No reply from the Arduino; state unknown, not retried.')
                    del self._pending[command_id]
            if self._restore_at is not None and now >= self._restore_at:
                self._restore_at = None
                if self._lights_on:
                    self.set_lights(True)

    # IoT worker side ----------------------------------------------------
    def next_command(self, module):
        with self._lock:
            self.tick()
            for job in self._queue:
                if job['module'] == module:
                    self._queue.remove(job)
                    self._pending[job['id']] = job
                    self._set(job, 'sending', 'Sending to the Arduino.')
                    return job['command'], job['id']
        return None

    def delivery(self, command_id, result):
        with self._lock:
            job = self._pending.get(command_id)
            if job is None or result.get('ok') is True:
                return
            del self._pending[command_id]
            if result.get('delivery') == 'not_sent':
                self._set(job, 'not_sent', 'Not sent; nothing was switched.')
            else:
                self._set(job, 'unknown', 'Delivery uncertain; check the device. Not retried.')

    def consume(self, event, module):
        with self._lock:
            if event.get('type') == 'info':
                raw = event.get('outputs')
                pins = set()
                if isinstance(raw, str) and re.fullmatch(r'\d{1,2}(,\d{1,2}){0,15}', raw):
                    pins = {int(p) for p in raw.split(',')} & set(DEFAULT_PINS)
                self._pins[module] = pins
                return
            job = self._pending.get(event.get('id'))
            if job is None or job['module'] != module:
                return
            del self._pending[job['id']]
            if event.get('type') == 'output':
                self._set(job, 'confirmed', 'Confirmed by the Arduino.')
            else:
                self._set(job, 'rejected', 'The Arduino rejected the command.')

    def _set(self, job, state, message):
        self._status[job['output']] = {'state': state, 'message': message, 'action': job['action'], 'at': self.clock()}

    def snapshot(self):
        with self._lock:
            now = self.clock()
            status = {key: dict(value, age_seconds=round(now - value['at'], 1)) for key, value in self._status.items()}
            return {'settings': {'modules': list(self.settings['modules']),
                                 'outputs': [dict(o) for o in self.settings['outputs']],
                                 'light_alert': dict(self.settings['light_alert'],
                                                     events=list(self.settings['light_alert']['events']))},
                    'status': status, 'attached': sorted(self._attached),
                    'pins': {m: sorted(p) for m, p in self._pins.items()}}
