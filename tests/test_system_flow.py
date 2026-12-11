"""Exercise the composed application over real local HTTP and the real IPC API.

Only MQTT/device behavior is simulated. Never accesses a paired board or keys.
"""
import base64
from collections import deque
from html.parser import HTMLParser
import importlib.util
import json
from pathlib import Path
import queue
import tempfile
import threading
import time
import unittest
from unittest.mock import patch
from urllib.parse import urlencode
from urllib.request import Request, urlopen
import sys

from werkzeug.security import generate_password_hash
from werkzeug.serving import make_server, WSGIRequestHandler

from core.management import ManagementConfig, intervals
from core.runtime import build_runtime
from main import parse_args

ROOT = Path(__file__).resolve().parents[1]


class FormToken(HTMLParser):
    def __init__(self, html):
        super().__init__()
        self.token = None
        self.feed(html)
    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == 'input' and attrs.get('name') == 'csrf':
            self.token = attrs['value']


class QuietRequests(WSGIRequestHandler):
    def log_request(self, *args, **kwargs):
        pass


class Device:
    def __init__(self):
        self.mode = 'diagnostic'
        self.values = {'dht_ms': 2000, 'gas_ms': 1000, 'telemetry_ms': 2000}
        self.commands = []
        self.incoming = queue.SimpleQueue()
        self.last = 0
        self.enrollment_id = None
        self.sample_time = 0
        self.gas_raw = 187
        self.motion = 0

    def telemetry(self):
        if self.mode == 'diagnostic':
            return {'demo': True}
        self.sample_time += 1000
        return {'type': 'telemetry', 'ts': self.sample_time,
                'dht': {'temp': 23.5, 'hum': 45, 'sample_ts': self.sample_time},
                'gas': {'raw': self.gas_raw, 'sample_ts': self.sample_time},
                'pir': {'motion': self.motion}, 'relay': {'on': 0}}


class SystemFlowTests(unittest.TestCase):
    def wait_until(self, predicate, *, timeout=8):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if predicate():
                return
            time.sleep(.02)
        self.fail('The composed application did not reach the expected state')

    def test_operator_workflow_and_restore_after_restart(self):
        spec = importlib.util.spec_from_file_location('workflow_gateway', ROOT / 'iot-protocol-pi/iot-service/iot_service.py')
        service = importlib.util.module_from_spec(spec)
        with patch.dict(sys.modules), patch.object(sys, 'path', [str(ROOT / 'iot-protocol-pi/pi'), *sys.path]):
            spec.loader.exec_module(service)
        device = Device()

        class MQTT:
            def __init__(self, psk):
                self.messages = deque()
            def subscribe_devices(self):
                pass
            def emit(self, kind, payload):
                self.messages.append(('iot/esp8266-01/' + kind, json.dumps(payload).encode(), False))
            def poll(self, timeout):
                while not device.incoming.empty():
                    event = device.incoming.get()
                    if event.get('type') == 'rfid' and device.enrollment_id:
                        event['enrollment_id'] = device.enrollment_id
                        device.enrollment_id = None
                    self.emit('event', event)
                if device.mode != 'silent' and time.monotonic() - device.last > .15:
                    device.last = time.monotonic()
                    self.emit('telemetry', device.telemetry())
            def command(self, target, payload):
                assert target == 'esp8266-01'
                command = payload['cmd']
                device.commands.append(command)
                if device.mode == 'diagnostic':
                    return
                if command.startswith('PARAMS '):
                    dht, gas, telemetry = command.split()[1:]
                    device.values = intervals({'dht_ms': dht, 'gas_ms': gas, 'telemetry_ms': telemetry})
                elif command == 'ENROLL':
                    device.enrollment_id = payload['id']
                    self.emit('event', {'type': 'ack', 'cmd': 'ENROLL', 'ts': 2000, 'id': payload['id']})
                    return
                else:
                    assert command == 'INFO', 'The operator workflow must never send relay or flash commands'
                self.emit('event', {'type': 'info', 'ts': 2000, 'id': payload['id'], 'fw': 'iot-2', 'rfid_enrollment': 1, **device.values})
            def close(self):
                pass

        with tempfile.TemporaryDirectory() as directory:
            directory = Path(directory)
            config_path = directory / 'management.json'
            password = 'workflow-test-password-only'
            config_path.write_text(json.dumps({'password_hash': generate_password_hash(password, method='pbkdf2:sha256:600000'),
                                               'secret': '24' * 32}))
            config_path.chmod(0o600)
            socket_path = directory / 'iot.sock'
            gateway = service.Gateway('00', MQTT)
            stop_gateway = threading.Event()
            gateway_thread = threading.Thread(target=service.serve, args=(gateway, socket_path, stop_gateway.is_set), daemon=True)
            gateway_thread.start()
            self.wait_until(socket_path.exists)
            args = parse_args(['--iot-device', '--iot-socket', str(socket_path), '--management-config', str(config_path), '--arm-delay', '0', '--history-path', str(directory / 'history.db')])
            authorization = 'Basic ' + base64.b64encode(f'admin:{password}'.encode()).decode()
            runtime = http = http_thread = None

            def start_application():
                nonlocal runtime, http, http_thread
                runtime = build_runtime(args)
                self.assertTrue(all(not w.is_alive() for w in runtime.workers))
                http = make_server('127.0.0.1', 0, runtime.app, threaded=True, request_handler=QuietRequests)
                for worker in runtime.workers:
                    worker.start()
                http_thread = threading.Thread(target=http.serve_forever, daemon=True)
                http_thread.start()

            def stop_application():
                if http:
                    http.shutdown()
                    http.server_close()
                    http_thread.join(3)
                if runtime:
                    for worker in runtime.workers:
                        worker.stop()
                    for worker in runtime.workers:
                        worker.join(3)
                        self.assertFalse(worker.is_alive())
                    runtime.close()

            def request(path, fields=None, authenticated=False, resident=False):
                headers = {'Authorization': authorization} if authenticated else {}
                if resident:
                    headers = {'Authorization': 'Basic ' + base64.b64encode(f'card-{card_id}:123456'.encode()).decode()}
                data = urlencode(fields).encode() if fields is not None else None
                with urlopen(Request(f'http://127.0.0.1:{http.server_port}{path}', data=data, headers=headers), timeout=5) as response:
                    return response.read().decode()

            def state():
                return json.loads(request('/api/state', authenticated=True))

            try:
                start_application()
                self.wait_until(lambda: state()['system']['stage'] == 'firmware')
                self.assertIn('Este necesar firmware-ul de senzori', request('/system?view=modern', authenticated=True))
                self.assertEqual(state()['sensors']['gas_raw']['value'], None)
                self.assertEqual(device.commands, [])
                device.mode = 'sensor'
                device.incoming.put({'type': 'boot', 'ts': 0})
                self.wait_until(lambda: runtime.management.snapshot()['firmware'] == 'iot-2')
                self.assertEqual(state()['system']['stage'], 'receiving')
                device.mode = 'silent'
                self.wait_until(lambda: state()['system']['stage'] == 'stale', timeout=12)
                self.wait_until(lambda: runtime.management.snapshot()['firmware'] is None)
                self.assertTrue(state()['transport']['broker_connected'])
                self.assertEqual(device.commands, ['INFO'])
                self.assertFalse(state()['device_check']['can_check'])
                device.mode = 'sensor'
                self.wait_until(lambda: runtime.management.snapshot()['firmware'] == 'iot-2')
                self.assertEqual(state()['system']['stage'], 'receiving')
                self.assertEqual(device.commands, ['INFO', 'INFO'])
                self.assertEqual(state()['device_check']['firmware'], 'iot-2')
                self.assertTrue(state()['device_check']['can_check'])
                link_events = json.loads(request('/api/history?kind=link', authenticated=True))['events']
                telemetry_edges = [event['value'] for event in link_events if event['key'] == 'arduino_telemetry']
                self.assertEqual(telemetry_edges, ['receiving', 'stale', 'receiving'])
                self.assertIn('Pachete de măsurători Arduino', request('/history?kind=link', authenticated=True))
                html = request('/manage/sensors?view=basic', authenticated=True)
                self.assertIn('basic.css', html)
                self.assertNotIn('<script', html)
                self.assertIn('/manage/cards?view=basic', html)
                csrf = FormToken(html).token
                self.assertTrue(csrf)
                request('/manage/sensors?view=basic', {'csrf': csrf, 'action': 'intervals',
                        'dht_ms': '4000', 'gas_ms': '2000', 'telemetry_ms': '5000'}, True)
                desired = {'dht_ms': 4000, 'gas_ms': 2000, 'telemetry_ms': 5000}
                self.wait_until(lambda: runtime.management.snapshot()['desired'] == desired)
                self.assertEqual(device.values, desired)
                self.assertEqual(runtime.management.snapshot()['operation']['status'], 'confirmed')
                request('/manage/cards?view=modern', {'csrf': csrf, 'action': 'enroll', 'label': 'Test resident', 'role': 'resident'}, True)
                self.wait_until(lambda: runtime.management.snapshot()['enrollment_phase'] == 'armed')
                self.assertEqual(state()['device_check']['enrollment']['phase'], 'armed')
                self.assertIsNone(state()['device_check']['enrollment']['card_id'])
                device.incoming.put({'type': 'rfid', 'ts': 2000, 'uid': '01020304'})
                self.wait_until(lambda: len(runtime.management.snapshot()['cards']) == 1)
                card_id = runtime.management.snapshot()['cards'][0]['id']
                self.assertEqual(state()['device_check']['enrollment']['card_id'], card_id)
                self.assertIn(f'id="card-{card_id}"', request('/manage/cards', authenticated=True))
                request('/manage/cards?view=modern', {'csrf': csrf, 'action': 'update_card', 'card_id': card_id,
                        'label': 'Test administrator', 'role': 'administrator'}, True)
                request('/manage/cards?view=modern', {'csrf': csrf, 'action': 'set_card_pin', 'card_id': card_id,
                        'pin': '123456'}, True)
                device.incoming.put({'type': 'rfid', 'ts': 3000, 'uid': '01020304'})
                self.wait_until(lambda: bool(runtime.management.residents._scans))
                console = request('/console/account?view=basic', resident=True)
                self.assertNotIn('device_check', json.loads(request('/api/state', resident=True)))
                console_csrf = FormToken(console).token
                self.assertIn('Test administrator', console)
                request('/console/account?view=basic', {'csrf': console_csrf, 'action': 'arm'}, resident=True)
                self.wait_until(lambda: runtime.home.snapshot()['alarm_state'] == 'armed')
                device.motion = 1
                self.wait_until(lambda: runtime.home.snapshot()['alarm_state'] == 'alarm')
                request('/console/account?view=basic', {'csrf': console_csrf, 'action': 'door'}, resident=True)
                self.wait_until(lambda: any(x['kind'] == 'door_unlock' and x['status'] == 'blocked' for x in runtime.home.snapshot()['actions']))
                device.gas_raw = 450
                self.wait_until(lambda: state()['software_sensors']['gas']['latched'])
                self.assertTrue(any(x['kind'] == 'gas_cutoff' and x['status'] == 'blocked' for x in runtime.home.snapshot()['actions']))
                device.gas_raw = 187
                self.assertNotIn('01020304', request('/api/state', authenticated=True))
                self.assertNotIn('Test administrator', request('/api/state', authenticated=True))
                self.assertNotIn('alarm_state', request('/api/state', authenticated=True))
                self.assertNotIn(b'01020304', config_path.with_suffix('.sqlite3').read_bytes())
                stop_application()
                before_restart = len(device.commands)
                device.values = {'dht_ms': 2000, 'gas_ms': 1000, 'telemetry_ms': 2000}
                device.incoming.put({'type': 'boot', 'ts': 0})
                # This scenario restarts the board before restarting the app.
                # Serialize a read through the real API after its boot is consumed.
                self.wait_until(device.incoming.empty)
                from core.iot import load_client
                load_client()('status', socket_path=str(socket_path), timeout=2)
                start_application()
                self.wait_until(lambda: device.values == desired and runtime.management.snapshot()['operation']['status'] == 'confirmed')
                self.assertEqual(device.commands[before_restart:], ['INFO', 'PARAMS 4000 2000 5000'])
                self.assertEqual(runtime.management.snapshot()['cards'][0]['role'], 'administrator')
                self.assertEqual(runtime.home.snapshot()['alarm_state'], 'alarm')
                self.assertTrue(state()['software_sensors']['gas']['latched'])
                request('/manage/cards?view=modern', {'csrf': csrf, 'action': 'delete_card', 'card_id': card_id,
                        'confirm_delete': 'yes'}, True)
                self.assertEqual(runtime.management.snapshot()['cards'], [])
                self.assertTrue(all(cmd in ('INFO', 'ENROLL') or cmd.startswith('PARAMS ') for cmd in device.commands))
            finally:
                stop_application()
                stop_gateway.set()
                gateway_thread.join(3)
                self.assertFalse(gateway_thread.is_alive())


if __name__ == '__main__':
    unittest.main()
