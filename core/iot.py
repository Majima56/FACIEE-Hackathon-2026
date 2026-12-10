"""Read the installed IoT gateway without MQTT credentials or a second controller."""

from collections import deque
import importlib.util
import json
import logging
import math
from pathlib import Path
import re
import sqlite3
from threading import Event, Thread
import time

from core.telemetry import readings_from_event
from core.paths import IOT_CLIENT_SOURCE

DEFAULT_SOCKET = '/run/iot-controller/control.sock'
DEFAULT_DEVICE = 'esp8266-01'
NO_SENSOR_RECORDS = ('IoT gateway connected, but no sensor records were received for the selected device. '
                     'Check the device ID and uploaded sensor sketch.')


def load_client():
    # Import only the credential-free stdlib client, never controller.py/service.
    path = IOT_CLIENT_SOURCE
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
            event = {**fields, 'type': kind, 'ts': payload.get('ts'), 'aggregate_sample': True}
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
    if payload.get('type') in ('gas', 'dht') and 'id' in payload and 'sample_ts' not in payload:
        # A legacy READ response can repeat a cached value under a new envelope ts.
        payload = dict(payload, aggregate_sample=True)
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
        self.available = False
        self.condition = 'unavailable'
        self.generation = 0
        self.event_age = 0
        self.event_replayed = False
        self.message = NO_SENSOR_RECORDS
        self._instance = None
        self._session = None
        self._after = 0
        self._pending = deque(maxlen=128)

    def _request(self, op, **fields):
        result = self._request_fn(op, socket_path=self.socket_path, timeout=self.timeout, **fields)
        if not isinstance(result, dict) or result.get('ok') is not True:
            raise RuntimeError('IoT API operation failed')
        self.available = True
        return result

    def invalidate(self):
        self.connected = False
        self.available = False
        self.condition = 'unavailable'
        self.message = 'Local IoT API unavailable; read-only acquisition will retry.'
        self._instance = None
        self._pending.clear()

    def _records(self, records, *, replayed=False):
        for row in records:
            if (row.get('device') != self.device
                    or row.get('kind') not in ('telemetry', 'state', 'event')):
                continue
            if row.get('session') != self._session:
                self.condition = 'old_session'
                self.message = 'Cached IoT data belongs to an earlier broker session; waiting for a new sensor report.'
                continue
            if row.get('retained') is not False:
                self.condition = 'retained'
                self.message = 'Retained IoT data cannot establish live readings; waiting for a new sensor report.'
                continue
            if row.get('truncated') is not False:
                self.condition = 'invalid'
                self.message = 'IoT payload was truncated and cannot be used as a sensor reading.'
                continue
            received = row.get('received_at')
            now = self._wall_clock()
            if (type(received) not in (int, float) or not 0 <= received <= now
                    or not math.isfinite(received)):
                self.condition = 'clock_error'
                self.message = 'IoT receipt timestamp is invalid or ahead of this process; check the Pi clock.'
                continue
            try:
                payload = json.loads(row['payload'])
            except (ValueError, KeyError, TypeError, RecursionError):
                self.condition = 'invalid'
                self.message = 'IoT payload is not valid UTF-8 sensor JSON; check the uploaded sketch.'
                continue
            if isinstance(payload, dict) and payload.get('demo') is True and 'type' not in payload:
                self.condition = 'diagnostic'
                self.message = ('Diagnostic-only IoT payload received; it contains no sensor readings. '
                                'Upload the sensor application sketch using the existing provisioning keys.')
                continue
            try:
                events = payload_events(payload)
                if 'id' in payload and (not isinstance(payload['id'], str)
                        or not re.fullmatch(r'[0-9a-f]{32}', payload['id'])):
                    raise ValueError('Invalid command ID')
            except (ValueError, KeyError, TypeError, RecursionError):
                self.condition = 'incompatible'
                self.message = 'IoT payload does not match the sensor schema; check the uploaded sketch.'
                continue
            self.message = None
            if any(event['type'] in ('dht', 'gas', 'pir', 'relay', 'rfid') for event in events):
                self.condition = 'receiving'
            for event in events:
                sample_age = ((event['ts'] - event['sample_ts']) & 0xFFFFFFFF) / 1000 if 'sample_ts' in event else 0
                self._pending.append((event, received - sample_age, replayed))

    def _snapshot(self):
        result = self._request('snapshot', device=self.device)
        self._pending.clear()
        self._instance, self._session = result['instance'], result['session']
        self._after = result['last_seq']
        self.connected = result['connected'] is True
        self.condition = 'waiting' if self.connected else 'broker_offline'
        self.message = NO_SENSOR_RECORDS if self.connected else 'IoT gateway is disconnected from the broker.'
        self.generation += 1
        if self.connected:
            self._records(sorted(result['records'], key=lambda row: row['seq']), replayed=True)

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
        event, received, self.event_replayed = self._pending.popleft()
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
                 reader_factory=IoTSensors, poll_seconds=.5, retry_seconds=3, management=None, home=None):
        super().__init__(name='iot-reader', daemon=True)
        self.state, self.device, self.socket_path = state, device, socket_path
        self.reader_factory = reader_factory
        self.management = management
        self.home = home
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
                        if self.management:
                            self.management.reset_session()
                        if self.home:
                            self.home.reset_inputs()
                    self.state.set_connected(reader.connected)
                    self.state.set_transport(available=getattr(reader, 'available', reader.connected),
                                             broker_connected=reader.connected,
                                             condition=getattr(reader, 'condition', 'receiving'))
                    self.state.set_link_message(reader.message)
                    if event is not None:
                        if self.management and event.get('type') == 'boot':
                            self.management.reset_session()
                        self.state.on_sensor_event(event, age_seconds=reader.event_age,
                                                   replayed=getattr(reader, "event_replayed", False))
                        if self.home:
                            self.home.consume(event, reader.event_age)
                        if self.management:
                            try:
                                # Cached scans must not start a new authenticated session.
                                if event.get("type") != "rfid" or not getattr(reader, "event_replayed", False):
                                    self.management.consume(event, reader.event_age)
                            except sqlite3.Error:
                                logging.error('Management storage unavailable; sensor acquisition continues')
                    if self.management:
                        command = self.management.next_command()
                        if command:
                            try:
                                result = reader.send(*command)
                            except (OSError, RuntimeError, ValueError):
                                result = {'ok': False, 'delivery': 'unknown'}
                            self.management.delivery(command[1], result)
                    if event is None:
                        if self.home:
                            self.home.tick()
                        self._stopping.wait(self.poll_seconds)
                except (OSError, ValueError, RuntimeError, KeyError, TypeError):
                    # Do not log payloads, identifiers, socket paths or credentials.
                    logging.warning('IoT interface unavailable; retrying read-only acquisition')
                    self.state.set_connected(False)
                    self.state.set_transport(available=False, broker_connected=False, condition='unavailable')
                    self.state.set_link_message('Local IoT API unavailable; read-only acquisition will retry.')
                    if reader is not None:
                        reader.invalidate()
                    if self.management:
                        self.management.reset_session()
                    if self.home:
                        self.home.reset_inputs()
                        self.home.tick()
                    self._stopping.wait(self.retry_seconds)
        finally:
            if reader is not None:
                reader.close()
            self.state.set_connected(False)
