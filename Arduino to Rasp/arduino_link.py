#!/usr/bin/env python3
"""Threaded Arduino API over the installed local IoT service; no credentials.

Callbacks run on the reader thread and must stay short. wait_connected() reports
broker connectivity; only fresh telemetry establishes recent device activity.
request() matches a unique request ID, never unrelated periodic telemetry.
Commands are never retried. See PROTOCOL.md for limits and build instructions.
"""
import argparse
import json
from pathlib import Path
import sys
import threading
import time
import uuid

# Permit direct execution from this directory, independent of the current cwd.
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from core.iot import DEFAULT_DEVICE, DEFAULT_SOCKET, IoTSensors


class ArduinoLink:
    def __init__(self, device=DEFAULT_DEVICE, *, socket_path=DEFAULT_SOCKET,
                 on_event=None, on_connect=None, on_disconnect=None, log=None,
                 reader_factory=IoTSensors):
        self.device = device
        self.on_event, self.on_connect, self.on_disconnect = on_event, on_connect, on_disconnect
        self._log = log or (lambda msg: print(f'[arduino_link] {msg}', file=sys.stderr, flush=True))
        self._reader = reader_factory(device, socket_path=socket_path)
        self.latest = {}
        self.last_rx = None
        self.last_command_result = None
        self._wait_lock = threading.Lock()
        self._waiters = {}
        self._connected = threading.Event()
        self._stop = threading.Event()
        self._thread = None

    @property
    def connected(self):
        return self._connected.is_set()

    def start(self):
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, name='arduino-iot-link', daemon=True)
        self._thread.start()

    def stop(self):
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=3)

    def wait_connected(self, timeout=10):
        return self._connected.wait(timeout)

    def _safe(self, fn, *args):
        if fn:
            try:
                fn(*args)
            except Exception:
                self._log('callback failed')

    def _connection(self, connected):
        was_connected = self.connected
        if connected:
            self._connected.set()
        else:
            self._connected.clear()
        if was_connected != connected:
            self._safe(self.on_connect if connected else self.on_disconnect)

    def _run(self):
        generation = None
        try:
            while not self._stop.is_set():
                try:
                    event = self._reader.read_event()
                    if generation != self._reader.generation:
                        self.latest.clear()
                        self.last_rx = None
                        generation = self._reader.generation
                    self._connection(self._reader.connected)
                    if event is None:
                        self._stop.wait(.5)
                    else:
                        self._handle_event(event, self._reader.event_age)
                except (OSError, RuntimeError, ValueError, KeyError, TypeError):
                    self._connection(False)
                    self._reader.invalidate()
                    self._log('IoT API unavailable; retrying reads')
                    self._stop.wait(3)
        finally:
            self._reader.close()
            self._connection(False)

    def _handle_event(self, event, age=0):
        event = dict(event, host_ts=time.time() - age)
        if event['type'] == 'boot':
            self.latest.clear()
        self.last_rx = time.monotonic() - age
        self.latest[event['type']] = event
        with self._wait_lock:
            waiter = self._waiters.get(event.get('id'))
            if waiter:
                if event['type'] == 'error':
                    waiter['error'] = event
                    waiter['done'].set()
                elif event['type'] in waiter['results']:
                    waiter['results'][event['type']] = event
                    if all(value is not None for value in waiter['results'].values()):
                        waiter['done'].set()
        self._safe(self.on_event, event)

    def send(self, command, *, command_id=None):
        """Return broker acceptance only. last_command_result carries delivery detail."""
        allowed = ('PING', 'INFO', 'RELAY 0', 'RELAY 1', 'READ ALL',
                   'READ DHT', 'READ GAS', 'READ PIR', 'READ RELAY')
        if command not in allowed:
            raise ValueError('Unsupported application command')
        try:
            self.last_command_result = self._reader.send(command, command_id or uuid.uuid4().hex)
        except (OSError, RuntimeError, ValueError):
            self.last_command_result = {'ok': False, 'delivery': 'unknown'}
        return self.last_command_result.get('ok') is True

    def request(self, command, expect, timeout=8):
        kinds = (expect,) if isinstance(expect, str) else tuple(expect)
        command_id = uuid.uuid4().hex
        waiter = {'done': threading.Event(), 'results': dict.fromkeys(kinds), 'error': None}
        with self._wait_lock:
            self._waiters[command_id] = waiter
        try:
            if self.send(command, command_id=command_id):
                waiter['done'].wait(timeout)
        finally:
            with self._wait_lock:
                self._waiters.pop(command_id, None)
        if waiter['error'] is not None:
            raise RuntimeError('Arduino rejected the command')
        return waiter['results'][kinds[0]] if isinstance(expect, str) else waiter['results']

    def read_dht(self, timeout=8):
        return self.request('READ DHT', 'dht', timeout)

    def read_gas(self, timeout=8):
        return self.request('READ GAS', 'gas', timeout)

    def read_pir(self, timeout=8):
        return self.request('READ PIR', 'pir', timeout)

    def read_relay(self, timeout=8):
        return self.request('READ RELAY', 'relay', timeout)

    def read_all(self, timeout=8):
        return self.request('READ ALL', ('dht', 'gas', 'pir', 'relay'), timeout)

    def set_relay(self, on, timeout=8):
        if type(on) is not bool:
            raise ValueError('Relay desired state must be boolean')
        return self.request('RELAY 1' if on else 'RELAY 0', 'relay', timeout)

    def ping(self, timeout=8):
        return self.request('PING', 'ack', timeout)

    def info(self, timeout=8):
        return self.request('INFO', 'info', timeout)


def _main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--device', default=DEFAULT_DEVICE)
    parser.add_argument('--socket', default=DEFAULT_SOCKET)
    sub = parser.add_subparsers(dest='cmd', required=True)
    sub.add_parser('monitor')
    sub.add_parser('ping')
    sub.add_parser('info')
    sub.add_parser('read').add_argument('sensor', choices=('dht', 'gas', 'pir', 'relay', 'all'))
    sub.add_parser('relay').add_argument('state', choices=('0', '1'))
    args = parser.parse_args()
    link = ArduinoLink(args.device, socket_path=args.socket,
                       on_event=(lambda ev: print(json.dumps(ev), flush=True)) if args.cmd == 'monitor' else None)
    link.start()
    try:
        if not link.wait_connected(10):
            print('IoT gateway unavailable. Check the service and iot-clients membership.', file=sys.stderr)
            return 1
        if args.cmd == 'monitor':
            while True:
                time.sleep(1)
        elif args.cmd == 'read':
            result = getattr(link, 'read_' + args.sensor)()
        elif args.cmd == 'relay':
            result = link.set_relay(args.state == '1')
        else:
            result = getattr(link, args.cmd)()
        print(json.dumps(result, indent=2))
        if result is None or (args.cmd == 'read' and args.sensor == 'all' and not all(result.values())):
            print('No correlated device response; command outcome may be unknown. Do not retry blindly.', file=sys.stderr)
            return 2
        return 0
    except KeyboardInterrupt:
        return 0
    except RuntimeError as exc:
        print(str(exc), file=sys.stderr)
        return 1
    finally:
        link.stop()


if __name__ == '__main__':
    raise SystemExit(_main())
