"""Read the installed IoT gateway without MQTT credentials or a second controller."""

from collections import deque
import importlib.util
import json
import logging
import math
from pathlib import Path
import re
from threading import Event, Thread
import time

from core.telemetry import readings_from_event

DEFAULT_SOCKET = '/run/iot-controller/control.sock'
DEFAULT_DEVICE = 'esp8266-01'


def load_client():
    # Import only the credential-free stdlib client, never controller.py/service.
    path = Path(__file__).resolve().parents[1] / 'iot-protocol-pi/iot-service/iot_client.py'
    if not path.is_file():
        path = Path('/usr/local/lib/iot-controller/iot_client.py')
    spec = importlib.util.spec_from_file_location('_iot_local_client', path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.request


def payload_events(payload):
    """Expand a full snapshot to the existing per-sensor callback contract."""
    if not isinstance(payload, dict):
        raise ValueError('Expected an event object')
    if payload.get('type') == 'telemetry':
        events = []
        for kind in ('dht', 'gas', 'pir', 'relay'):
            fields = payload.get(kind)
            if not isinstance(fields, dict):
                raise ValueError('Incomplete telemetry snapshot')
            event = {**fields, 'type': kind, 'ts': payload.get('ts')}
            if 'id' in payload:
                event['id'] = payload['id']
            readings_from_event(event)
            events.append(event)
        return events
    if payload.get('type') in ('info', 'error'):
        if type(payload.get('ts')) is not int or not 0 <= payload['ts'] <= 0xFFFFFFFF:
            raise ValueError('Invalid uptime')
        if payload['type'] == 'error' and not isinstance(payload.get('msg'), str):
            raise ValueError('Invalid error')
    else:
        readings_from_event(payload)
    return [payload]


class IoTSensors:
    """Bounded snapshot/history reader. Reads may retry; commands never retry.

    connected means gateway/broker availability, not device liveness. event_age
    preserves gateway receipt age, including cached startup data. generation
    changes on discontinuities so consumers can invalidate change-only readings.
    """

    def __init__(self, device=DEFAULT_DEVICE, *, socket_path=DEFAULT_SOCKET,
                 timeout=2, request_fn=None, wall_clock=time.time):
        if not isinstance(device, str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,48}', device):
            raise ValueError('Invalid device ID')
        self.device, self.socket_path, self.timeout = device, str(socket_path), timeout
        self._request_fn = request_fn or load_client()
        self._wall_clock = wall_clock
        self.connected = False
        self.generation = 0
        self.event_age = 0
        self._instance = None
        self._session = None
        self._after = 0
        self._pending = deque(maxlen=128)

    def _request(self, op, **fields):
        result = self._request_fn(op, socket_path=self.socket_path, timeout=self.timeout, **fields)
        if not isinstance(result, dict) or result.get('ok') is not True:
            raise RuntimeError('IoT API operation failed')
        return result

    def invalidate(self):
        self.connected = False
        self._instance = None
        self._pending.clear()

    def _records(self, records):
        for row in records:
            if (row.get('device') != self.device or row.get('session') != self._session
                    or row.get('retained') is not False or row.get('truncated') is not False
                    or row.get('kind') not in ('telemetry', 'state', 'event')):
                continue
            received = row.get('received_at')
            now = self._wall_clock()
            if (type(received) not in (int, float) or not 0 <= received <= now
                    or not math.isfinite(received)):
                continue
            try:
                payload = json.loads(row['payload'])
                events = payload_events(payload)
                if 'id' in payload and (not isinstance(payload['id'], str)
                        or not re.fullmatch(r'[0-9a-f]{32}', payload['id'])):
                    continue
            except (ValueError, KeyError, TypeError, RecursionError):
                continue
            for event in events:
                self._pending.append((event, received))

    def _snapshot(self):
        result = self._request('snapshot', device=self.device)
        self._pending.clear()
        self._instance, self._session = result['instance'], result['session']
        self._after = result['last_seq']
        self.connected = result['connected'] is True
        self.generation += 1
        if self.connected:
            self._records(sorted(result['records'], key=lambda row: row['seq']))

    def read_event(self):
        if not self._pending:
            if self._instance is None:
                self._snapshot()
            else:
                status = self._request('status')
                if (status['instance'] != self._instance or status['session'] != self._session
                        or (status['connected'] is True) != self.connected):
                    self._snapshot()
                elif self.connected:
                    page = self._request('events', after=self._after, instance=self._instance, limit=32)
                    if page['reset'] or page['gap']:
                        self._snapshot()
                    elif any(r['session'] != self._session for r in page['records']):
                        self._snapshot()
                    else:
                        self._after = page['next_after']
                        self._records(page['records'])
        if not self._pending:
            return None
        event, received = self._pending.popleft()
        self.event_age = max(0, self._wall_clock() - received)
        return event

    def send(self, command, command_id):
        # Return the original delivery result. PUBACK is never execution proof.
        return self._request_fn('command', socket_path=self.socket_path,
                                timeout=self.timeout, device=self.device,
                                data={'cmd': command, 'id': command_id})

    def close(self):
        self.invalidate()


class IoTWorker(Thread):
    def __init__(self, state, device=DEFAULT_DEVICE, *, socket_path=DEFAULT_SOCKET,
                 reader_factory=IoTSensors, poll_seconds=.5, retry_seconds=3):
        super().__init__(name='iot-reader', daemon=True)
        self.state, self.device, self.socket_path = state, device, socket_path
        self.reader_factory = reader_factory
        self.poll_seconds, self.retry_seconds = poll_seconds, retry_seconds
        self._stopping = Event()

    def stop(self):
        self._stopping.set()

    def run(self):
        reader = None
        generation = None
        try:
            while not self._stopping.is_set():
                try:
                    if reader is None:
                        reader = self.reader_factory(self.device, socket_path=self.socket_path)
                    event = reader.read_event()
                    if generation != reader.generation:
                        self.state.set_connected(False)
                        generation = reader.generation
                    self.state.set_connected(reader.connected)
                    if event is not None:
                        self.state.on_sensor_event(event, age_seconds=reader.event_age)
                    else:
                        self._stopping.wait(self.poll_seconds)
                except (OSError, ValueError, RuntimeError, KeyError, TypeError):
                    # Do not log payloads, identifiers, socket paths or credentials.
                    logging.warning('IoT interface unavailable; retrying read-only acquisition')
                    self.state.set_connected(False)
                    if reader is not None:
                        reader.invalidate()
                    self._stopping.wait(self.retry_seconds)
        finally:
            if reader is not None:
                reader.close()
            self.state.set_connected(False)
