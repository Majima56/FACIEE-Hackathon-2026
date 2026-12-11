import importlib.util
import json
from pathlib import Path
import tempfile
import threading
import time
import unittest
from unittest.mock import patch
import sys

from core.iot import IoTSensors, IoTWorker, probe_cache
from core.state import StateStore
from Interfata.app import create_app
from main import parse_args

ROOT = Path(__file__).resolve().parents[1]
SAMPLE = {'type': 'telemetry', 'ts': 2000, 'dht': {'temp': 23.5, 'hum': 45},
          'gas': {'raw': 187}, 'pir': {'motion': 0}, 'relay': {'on': 0}}


def load_module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class API:
    def __init__(self):
        self.instance = 'one'
        self.session = 1
        self.connected = True
        self.seq = 1
        self.rows = [self.row(SAMPLE)]
        self.history = []
        self.gap = False
        self.calls = []

    def row(self, payload, **overrides):
        return dict(seq=self.seq, received_at=100, session=self.session, device='esp8266-01',
                    kind='telemetry', retained=False, truncated=False,
                    payload=json.dumps(payload), **overrides)

    def request(self, op, **fields):
        self.calls.append((op, fields))
        result = dict(ok=True, instance=self.instance, session=self.session,
                      connected=self.connected, last_seq=self.seq)
        if op == 'snapshot':
            result['records'] = self.rows
        elif op == 'events':
            rows = [r for r in self.history if r['seq'] > fields['after']]
            result.update(records=rows, reset=False, gap=self.gap,
                          next_after=rows[-1]['seq'] if rows else fields['after'])
            self.gap = False
        return result


class IoTTests(unittest.TestCase):
    def setUp(self):
        self.api = API()
        self.reader = IoTSensors(request_fn=self.api.request, wall_clock=lambda: 120)

    def drain(self):
        events = []
        for _ in range(20):
            event = self.reader.read_event()
            if event is None:
                break
            events.append(event)
        return events

    def test_snapshot_expands_all_sensors_and_preserves_receipt_age(self):
        state = StateStore(source='iot', clock=lambda: 50)
        state.set_connected(True)
        for event in self.drain():
            state.on_sensor_event(event, age_seconds=self.reader.event_age)
        data = state.snapshot()
        self.assertEqual(data['sensors']['temperature']['value'], 23.5)
        self.assertEqual(data['sensors']['motion']['value'], False)
        self.assertEqual(data['sensors']['relay_on']['value'], False)
        self.assertEqual(data['sensors']['gas_raw']['age_seconds'], 20)
        self.assertEqual(data['link']['status'], 'stale')
        for view in ('basic', 'modern'):
            html = create_app(state, protect=False).test_client().get('/?view=' + view).text
            self.assertIn('Arduino wireless', html)
            self.assertIn('Expirat', html)
        self.assertNotIn('command', [op for op, _ in self.api.calls])

    def test_device_sample_age_is_preserved_in_addition_to_gateway_cache_age(self):
        sample = dict(SAMPLE, ts=10000, dht={'temp': 23.5, 'hum': 45, 'sample_ts': 4000},
                      gas={'raw': 187, 'sample_ts': 2000})
        self.api.rows = [self.api.row(sample)]
        self.assertEqual(self.reader.read_event()['type'], 'dht')
        self.assertEqual(self.reader.event_age, 26)
        self.assertEqual(self.reader.read_event()['type'], 'gas')
        self.assertEqual(self.reader.event_age, 28)
        self.assertEqual(self.reader.telemetry_age, 20)

    def test_cache_probe_is_redacted_and_does_not_send_commands(self):
        self.api.rows = [self.api.row({'demo': True})]
        with patch('core.iot.load_client', return_value=self.api.request):
            reports = list(probe_cache('esp8266-01', pause=lambda _: None))
        self.assertEqual([op for op, _ in self.api.calls], ['snapshot'] * 3)
        self.assertTrue(all(report['broker_connected'] and report['condition'] == 'diagnostic'
                            and report['measurement_packet_age_seconds'] is None for report in reports))
        self.assertNotIn('payload', reports[0])

    def test_cache_probe_distinguishes_a_cached_packet_from_a_new_arrival(self):
        def otherwise_same_reading(_):
            if len(self.api.calls) == 2:
                self.api.rows[0]['received_at'] += 3

        with patch('core.iot.load_client', return_value=self.api.request):
            reports = list(probe_cache('esp8266-01', pause=otherwise_same_reading))
        self.assertEqual([row['new_measurement_packet'] for row in reports], [None, False, True])

    def test_diagnostic_firmware_payload_explains_wait_without_inventing_readings(self):
        self.api.rows = [self.api.row({'demo': True})]
        self.assertEqual(self.drain(), [])
        self.assertTrue(self.reader.connected)
        self.assertIn('Diagnostic-only', self.reader.message)
        state = StateStore(source='iot')
        state.set_connected(True)
        state.set_link_message(self.reader.message)
        data = state.snapshot()
        self.assertEqual(data['link']['status'], 'waiting')
        self.assertTrue(all(r['value'] is None for r in data['sensors'].values()))
        client = create_app(state, protect=False).test_client()
        self.assertIn('Diagnostic-only', client.get('/api/state').json['link']['message'])
        for view in ('basic', 'modern'):
            self.assertIn('fără măsurători', client.get('/?view=' + view).text)
        self.assertTrue(all(op in ('snapshot', 'status', 'events') for op, _ in self.api.calls))

    def test_rejection_messages_distinguish_filters_without_echoing_payload(self):
        original = self.api.rows[0]
        for changes, text in (
            ({'session': 0}, 'earlier broker session'),
            ({'retained': True}, 'Retained'),
            ({'truncated': True}, 'truncated'),
            ({'received_at': 121}, 'Pi clock'),
            ({'payload': '{secret-uid'}, 'not valid'),
            ({'payload': json.dumps({'uid': '231BB5FA'})}, 'sensor schema'),
            ({'payload': json.dumps(dict(SAMPLE, id='bad'))}, 'sensor schema'),
        ):
            with self.subTest(changes=changes):
                self.api.rows = [dict(original, **changes)]
                self.reader.invalidate()
                self.assertEqual(self.drain(), [])
                self.assertIn(text, self.reader.message)
                self.assertNotIn('231BB5FA', self.reader.message)
                self.assertNotIn('secret-uid', self.reader.message)

    def test_no_selected_device_records_gives_configuration_hint(self):
        self.api.rows = [dict(self.api.rows[0], device='another-device')]
        self.assertEqual(self.drain(), [])
        self.assertIn('Check the device ID', self.reader.message)

    def test_worker_updates_waiting_reason_and_clears_it_after_valid_telemetry(self):
        self.api.rows = [self.api.row({'demo': True})]
        state = StateStore(source='iot')
        worker = IoTWorker(state, reader_factory=lambda *a, **k: self.reader,
                           poll_seconds=.001)
        worker.start()
        try:
            deadline = time.monotonic() + 2
            while not state.snapshot()['link']['message'] and time.monotonic() < deadline:
                time.sleep(.001)
            self.assertEqual(state.snapshot()['link']['status'], 'waiting')
            self.assertIn('Diagnostic-only', state.snapshot()['link']['message'])
            self.api.seq = 2
            self.api.history = [self.api.row(SAMPLE)]
            deadline = time.monotonic() + 2
            while state.snapshot()['sensors']['relay_on']['value'] is None and time.monotonic() < deadline:
                time.sleep(.001)
            self.assertEqual(state.snapshot()['sensors']['gas_raw']['value'], 187)
            self.assertIsNone(state.snapshot()['link']['message'])
        finally:
            worker.stop()
            worker.join(3)
        self.assertFalse(worker.is_alive())

    def test_bad_wrong_device_retained_truncated_and_old_session_do_not_refresh(self):
        original = self.api.rows[0]
        variants = [dict(original, **change) for change in (
            {'device': 'other'}, {'session': 0}, {'retained': True}, {'truncated': True},
            {'payload': '{"demo":true}'}, {'payload': '[]'}, {'payload': '{'},
            {'payload': json.dumps(dict(SAMPLE, gas={'raw': 2000}))},
            {'received_at': 121}, {'received_at': 10**500}, {'received_at': True},
            {'payload': json.dumps(dict(SAMPLE, id='invalid'))},
        )]
        for row in variants:
            with self.subTest(row=str(row)[:90]):
                self.api.rows = [row]
                self.reader.invalidate()
                self.assertEqual(self.drain(), [])

    def test_restart_reconnect_and_history_gap_resnapshot(self):
        self.drain()
        generation = self.reader.generation
        self.api.connected = False
        self.assertEqual(self.drain(), [])
        self.assertFalse(self.reader.connected)
        self.api.connected = True
        self.api.session = 2
        self.assertEqual(self.drain(), [])  # cache still belongs to old broker session
        self.api.instance = 'two'
        self.api.seq = 0
        self.api.rows = [self.api.row(SAMPLE)]
        self.assertEqual(len(self.drain()), 4)
        self.api.gap = True
        self.assertEqual(len(self.drain()), 4)
        self.assertGreater(self.reader.generation, generation)
        self.assertEqual(self.reader._instance, 'two')

    def test_independent_history_cursor_and_rfid_redaction(self):
        self.drain()
        self.api.seq += 1
        self.api.history = [self.api.row({'type': 'rfid', 'ts': 3000, 'uid': '231BB5FA'})]
        events = self.drain()
        self.assertEqual(len(events), 1)
        self.assertEqual(self.drain(), [])
        state = StateStore(source='iot')
        state.set_connected(True)
        state.on_sensor_event(events[0])
        self.assertNotIn('231BB5FA', str(state.snapshot()))

    def test_cli_selection_and_invalid_device(self):
        self.assertEqual(parse_args(['--iot-device']).iot_device, 'esp8266-01')
        self.assertEqual(parse_args(['--iot-device', 'node-2', '--vision']).iot_device, 'node-2')
        for argv in (['--iot-device', 'bad/#'], ['--iot-device', ''], ['--iot-device', '--demo'],
                     ['--iot-device', '--serial-port', '/dev/nope']):
            with patch('sys.stderr'), self.assertRaises(SystemExit):
                parse_args(argv)

    def test_standalone_reader_uses_iot_and_only_updates_state_on_reports(self):
        from core.arduino import load_reader
        module = sys.modules[load_reader().__module__]
        reader = module.ArduinoSensors(request_fn=self.api.request, wall_clock=lambda: 120)
        for _ in range(4):
            self.assertIsNotNone(reader.read_event())
        self.assertEqual(reader.data.temperature, 23.5)
        self.assertIs(reader.data.relay_on, False)
        reader.set_relay(True)  # simulated API only; PUBACK must not alter reported state
        self.assertIs(reader.data.relay_on, False)
        op, fields = self.api.calls[-1]
        self.assertEqual(op, 'command')
        self.assertEqual(fields['data']['cmd'], 'RELAY 1')
        self.assertEqual(len(fields['data']['id']), 32)
        self.assertAlmostEqual(reader.data.received_at, time.time() - 20, delta=.2)

    def test_command_response_requires_matching_id_and_never_retries(self):
        module = load_module('manual_iot_link', ROOT / 'SmartHome/Arduino to Rasp/arduino_link.py')
        link = module.ArduinoLink(reader_factory=lambda *a, **k: self.reader)
        calls = []

        def send(command, command_id):
            calls.append(command_id)
            link._handle_event({'type': 'gas', 'ts': 3000, 'raw': 999})
            link._handle_event({'type': 'gas', 'ts': 3000, 'raw': 998, 'id': '0' * 32})
            link._handle_event({'type': 'gas', 'ts': 3000, 'raw': 42, 'id': command_id})
            return {'ok': True, 'broker_acknowledged': True, 'device_execution_confirmed': False}

        self.reader.send = send
        self.assertEqual(link.read_gas(timeout=.01)['raw'], 42)
        self.assertEqual(len(calls), 1)
        self.reader.send = lambda *a: {'ok': False, 'delivery': 'unknown'}
        self.assertIsNone(link.set_relay(False, timeout=.01))
        self.assertEqual(link.last_command_result['delivery'], 'unknown')
        self.assertEqual(len(calls), 1)

    def test_worker_survives_socket_failure_and_stops(self):
        state = StateStore(source='iot')
        calls = []
        reader = self.reader
        original = reader.read_event

        def read():
            calls.append(1)
            if len(calls) == 1:
                raise OSError('socket missing')
            if len(calls) >= 6:
                worker.stop()
            return original()

        reader.read_event = read
        worker = IoTWorker(state, reader_factory=lambda *a, **k: reader,
                           retry_seconds=.001, poll_seconds=.001)
        with self.assertLogs(level='WARNING'):
            worker.start()
            worker.join(2)
        self.assertFalse(worker.is_alive())
        self.assertEqual(state.snapshot()['sensors']['gas_raw']['value'], 187)
        self.assertEqual(state.snapshot()['link']['status'], 'disconnected')

    def test_worker_survives_unexpected_errors_and_keeps_reading(self):
        state = StateStore(source='iot')
        reader = self.reader
        original = reader.read_event
        calls = []

        class Home:
            def __init__(self):
                self.ticks = 0
            def consume(self, *a): pass
            def reset_inputs(self): pass
            def tick(self):
                self.ticks += 1
                if self.ticks == 1:
                    raise AttributeError('simulated bug')

        class Outputs:
            def attach(self, module): pass
            def reset(self, module): pass
            def consume(self, event, module): pass
            def next_command(self, module): return ('OUT 22 1', 'c' * 32) if not calls[1:] else None
            def delivery(self, command_id, result): self.result = result

        outputs = Outputs()
        reader.send = lambda *a: None          # a service answering JSON null

        def read():
            calls.append(1)
            if len(calls) >= 8:
                worker.stop()
            return original() if len(calls) % 2 else None

        reader.read_event = read
        worker = IoTWorker(state, reader_factory=lambda *a, **k: reader, home=Home(), outputs=outputs,
                           retry_seconds=.001, poll_seconds=.001)
        with self.assertLogs(level='ERROR') as logs:
            worker.start()
            worker.join(2)
        self.assertFalse(worker.is_alive())
        self.assertGreaterEqual(len(calls), 8)
        self.assertEqual(outputs.result, {'ok': False, 'delivery': 'unknown'})
        self.assertIn('unexpected AttributeError', logs.output[0])
        self.assertNotIn('simulated bug', logs.output[0])

    def test_real_gateway_and_client_over_unix_socket(self):
        # Import service source without starting libmosquitto or touching the live service.
        with patch.dict(sys.modules), patch.object(sys, 'path', [str(ROOT / 'iot-protocol-pi/pi'), *sys.path]):
            service = load_module('test_iot_gateway', ROOT / 'iot-protocol-pi/iot-service/iot_service.py')
        from collections import deque

        class MQTT:
            def __init__(self, psk):
                self.messages = deque()
            def subscribe_devices(self):
                self.messages.append(('iot/esp8266-01/telemetry', json.dumps(SAMPLE).encode(), False))
            def poll(self, timeout):
                pass
            def close(self):
                pass

        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'iot.sock'
            stopped = threading.Event()
            gateway = service.Gateway('00', MQTT)
            thread = threading.Thread(target=service.serve, args=(gateway, path, stopped.is_set), daemon=True)
            thread.start()
            try:
                deadline = time.monotonic() + 2
                while not path.exists() and time.monotonic() < deadline:
                    time.sleep(.005)
                reader = IoTSensors(socket_path=path)
                events = [reader.read_event() for _ in range(4)]
                self.assertEqual([e['type'] for e in events], ['dht', 'gas', 'pir', 'relay'])
                self.assertTrue(reader.connected)
                state = StateStore(source='iot')
                worker = IoTWorker(state, socket_path=path, poll_seconds=.01)
                worker.start()
                try:
                    deadline = time.monotonic() + 2
                    while state.snapshot()['sensors']['relay_on']['value'] is None and time.monotonic() < deadline:
                        time.sleep(.005)
                    self.assertEqual(state.snapshot()['sensors']['gas_raw']['value'], 187)
                    client = create_app(state, protect=False).test_client()
                    self.assertEqual(client.get('/api/state').json['link']['status'], 'current')
                    self.assertIn('Arduino wireless', client.get('/?view=basic').text)
                    self.assertIn('23.5', client.get('/?view=modern').text)
                finally:
                    worker.stop()
                    worker.join(3)
                self.assertFalse(worker.is_alive())
                self.assertEqual(state.snapshot()['link']['status'], 'disconnected')
            finally:
                stopped.set()
                thread.join(3)
            self.assertFalse(thread.is_alive())


if __name__ == '__main__':
    unittest.main()
