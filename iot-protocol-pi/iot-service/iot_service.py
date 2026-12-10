#!/usr/bin/env python3
"""Local IoT gateway. One thread owns MQTT and serves one bounded IPC request at a time."""
import argparse
import base64
from collections import OrderedDict, deque
import json
import logging
import os
from pathlib import Path
import re
import select
import signal
import socket
import time
import uuid

from controller import Controller

LOG = logging.getLogger('iot-controller')
SOCKET = '/run/iot-controller/control.sock'
TOPIC = re.compile(r'iot/([A-Za-z0-9_-]{1,48})/(telemetry|event|state|status|capabilities)')
DEVICE = re.compile(r'[A-Za-z0-9_-]{1,48}')
MAX_REQUEST = 8192
MAX_PAYLOAD = 4096


def reject_constant(value):
    raise ValueError('Non-finite JSON number')


def parse_json(raw):
    return json.loads(raw, parse_constant=reject_constant)


def encode(obj):
    return json.dumps(obj, ensure_ascii=True, allow_nan=False, separators=(',', ':')).encode() + b'\n'


def receive_request(conn):
    deadline = time.monotonic() + 1.0
    data = bytearray()
    while True:
        left = deadline - time.monotonic()
        if left <= 0:
            raise TimeoutError('Request deadline exceeded')
        conn.settimeout(left)
        chunk = conn.recv(min(4096, MAX_REQUEST + 1 - len(data)))
        if not chunk:
            raise ValueError('Incomplete request')
        data.extend(chunk)
        if len(data) > MAX_REQUEST:
            raise ValueError('Request too large')
        if b'\n' in data:
            line, _, extra = data.partition(b'\n')
            if extra.strip():
                raise ValueError('One request per connection')
            return parse_json(line)


class Gateway:
    def __init__(self, psk, factory=Controller):
        self.psk = psk
        self.factory = factory
        self.mqtt = None
        self.instance = uuid.uuid4().hex
        self.session = 0
        self.seq = 0
        self.history = deque(maxlen=256)
        self.latest = OrderedDict()
        self.retry_at = 0.0
        self.backoff = 1
        self.error = None

    def disconnect(self, exc=None):
        if self.mqtt is not None:
            try:
                self.mqtt.close()
            except Exception:
                LOG.warning('MQTT cleanup failed')
        self.mqtt = None
        if exc is not None:
            self.error = str(exc)
            LOG.warning('MQTT unavailable: %s; retry in %ss', self.error, self.backoff)
            self.retry_at = time.monotonic() + self.backoff
            self.backoff = min(16, 2 * self.backoff)

    def tick(self):
        if self.mqtt is None:
            if time.monotonic() < self.retry_at:
                return
            try:
                self.mqtt = self.factory(psk=self.psk)
                self.mqtt.subscribe_devices()
                self.session += 1
                self.error = None
                self.backoff = 1
                LOG.info('MQTT connected and subscribed (session %d)', self.session)
            except Exception as exc:
                self.disconnect(exc)
                return
        try:
            self.mqtt.poll(0)
            self.drain()
        except Exception as exc:
            self.disconnect(exc)

    def drain(self):
        while self.mqtt.messages:
            topic, payload, retained = self.mqtt.messages.popleft()
            match = TOPIC.fullmatch(topic)
            if not match:
                continue
            device, kind = match.groups()
            self.seq += 1
            row = {'seq': self.seq, 'received_at': time.time(), 'session': self.session,
                   'device': device, 'kind': kind, 'topic': topic, 'retained': retained,
                   'truncated': len(payload) > MAX_PAYLOAD}
            data = payload[:MAX_PAYLOAD]
            try:
                row['payload'] = data.decode('utf-8')
            except UnicodeDecodeError:
                row['payload_b64'] = base64.b64encode(data).decode('ascii')
            self.history.append(row)
            if kind != 'event':
                key = (device, kind)
                self.latest[key] = row
                self.latest.move_to_end(key)
                while len(self.latest) > 256:
                    self.latest.popitem(last=False)

    def handle(self, request):
        if not isinstance(request, dict):
            raise ValueError('Expected JSON object')
        op = request.get('op')
        if op == 'status':
            return {'ok': True, 'connected': self.mqtt is not None,
                    'instance': self.instance, 'session': self.session,
                    'last_error': self.error, 'last_seq': self.seq}
        if op == 'snapshot':
            device = request.get('device')
            if device is not None and (not isinstance(device, str) or not DEVICE.fullmatch(device)):
                raise ValueError('Invalid device ID')
            return {'ok': True, 'instance': self.instance, 'connected': self.mqtt is not None,
                    'session': self.session, 'last_seq': self.seq,
                    'records': [row for (d, _), row in self.latest.items() if device is None or d == device]}
        if op == 'events':
            after = request.get('after', 0)
            limit = request.get('limit', 32)
            if type(after) is not int or after < 0 or type(limit) is not int or not 1 <= limit <= 32:
                raise ValueError('Invalid event cursor or limit')
            reset = request.get('instance', self.instance) != self.instance or after > self.seq
            if reset:
                after = 0
            oldest = self.history[0]['seq'] if self.history else self.seq + 1
            gap = after < oldest - 1
            rows = [r for r in self.history if r['seq'] > after][:limit]
            return {'ok': True, 'instance': self.instance, 'reset': reset, 'gap': gap,
                    'last_seq': self.seq, 'next_after': rows[-1]['seq'] if rows else after,
                    'records': rows}
        if op == 'command':
            device, data = request.get('device'), request.get('data')
            if not isinstance(device, str) or not DEVICE.fullmatch(device):
                raise ValueError('Invalid device ID')
            if not isinstance(data, dict):
                raise ValueError('Command data must be an object')
            payload = json.dumps(data, separators=(',', ':'), ensure_ascii=True, allow_nan=False).encode()
            if len(payload) > 384:
                raise ValueError('Command exceeds 384 bytes')
            if self.mqtt is None:
                return {'ok': False, 'error': 'MQTT unavailable', 'delivery': 'not_sent'}
            try:
                self.mqtt.command(device, data)
                self.drain()
            except Exception as exc:
                self.disconnect(exc)
                return {'ok': False, 'error': 'MQTT send failed; delivery uncertain', 'delivery': 'unknown'}
            return {'ok': True, 'broker_acknowledged': True, 'device_execution_confirmed': False}
        raise ValueError('Unknown operation')


def serve(gateway, path, stopped):
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as listener:
        # RuntimeDirectory is private to the service owner for writes. systemd removes
        # stale sockets on stop. Never unlink an existing path belonging to another daemon.
        listener.bind(str(path))
        os.chmod(path, 0o660)
        listener.listen(16)
        LOG.info('Local API listening on %s', path)
        try:
            while not stopped():
                gateway.tick()
                ready, _, _ = select.select([listener], [], [], 0.1)
                if not ready:
                    continue
                conn, _ = listener.accept()
                with conn:
                    try:
                        request = receive_request(conn)
                        response = gateway.handle(request)
                    except (ValueError, UnicodeError, RecursionError, TimeoutError, OSError):
                        # Do not log request content or expose parser internals.
                        response = {'ok': False, 'error': 'Invalid request, operation or arguments'}
                    try:
                        conn.settimeout(1.0)
                        conn.sendall(encode(response))
                    except OSError:
                        pass
        finally:
            gateway.disconnect()
            Path(path).unlink(missing_ok=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--socket', default=SOCKET)
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format='%(levelname)s %(message)s')
    psk = (Path(os.environ['CREDENTIALS_DIRECTORY']) / 'psk').read_text(encoding='ascii').strip()
    if not re.fullmatch(r'(?:[0-9a-fA-F]{2})+', psk):
        raise SystemExit('Invalid controller credential')
    stop = False
    def terminate(*_):
        nonlocal stop
        stop = True
    signal.signal(signal.SIGTERM, terminate)
    signal.signal(signal.SIGINT, terminate)
    serve(Gateway(psk), args.socket, lambda: stop)


if __name__ == '__main__':
    main()
