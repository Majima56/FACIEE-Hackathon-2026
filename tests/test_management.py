"""Administration tests use private temporary files and fake device events only."""
import base64
import json
import sqlite3
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from werkzeug.security import generate_password_hash

from core.management import Management, ManagementConfig
from core.state import StateStore
from Interfata.app import create_app


class ManagementTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # Test fixture only, never a deployment credential.
        cls.password = 'test-only-admin-password'
        cls.password_hash = generate_password_hash(cls.password, method='pbkdf2:sha256:600000')

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / 'management.json'
        self.path.write_text(json.dumps({'password_hash': self.password_hash, 'secret': '42' * 32}))
        self.path.chmod(0o600)
        self.now = 100.0
        self.state = StateStore(source='iot', clock=lambda: self.now)
        self.state.set_connected(True)
        self.state.on_sensor_event({'type': 'gas', 'ts': 1, 'raw': 200})
        self.config = ManagementConfig.load(self.path)
        self.manager = Management(self.state, self.config, clock=lambda: self.now)
        self.client = create_app(self.state, management=self.manager).test_client()
        value = base64.b64encode(f'admin:{self.password}'.encode()).decode()
        self.auth = {'Authorization': 'Basic ' + value}

    def post(self, action, **fields):
        return self.client.post('/manage', data={'csrf': self.config.csrf, 'action': action, **fields}, headers=self.auth)

    def confirm_info(self, requested=None, firmware='iot-2'):
        command, command_id = self.manager.next_command()
        self.manager.delivery(command_id, {'ok': True})
        values = requested or {'dht_ms': 2000, 'gas_ms': 1000, 'telemetry_ms': 2000}
        self.now += .1
        self.manager.consume({'type': 'info', 'id': command_id, 'fw': firmware, 'rfid_enrollment': 1, 'ts': 2, **values}, 0)
        return command

    def enable_enrollment(self):
        if not self.manager.snapshot()['enrollment_supported']:
            self.manager.check_device()
            self.confirm_info()

    def confirm_enrollment(self):
        command, command_id = self.manager.next_command()
        self.assertEqual(command, 'ENROLL')
        self.manager.delivery(command_id, {'ok': True})
        self.now += .001
        self.manager.consume({'type': 'ack', 'cmd': 'ENROLL', 'id': command_id, 'ts': 2}, 0)

    def arm(self, label, role):
        self.enable_enrollment()
        self.manager.enroll(label, role)
        self.confirm_enrollment()

    def scan(self, uid='231BB5FA', age=0, *, tagged=True):
        event = {'type': 'rfid', 'ts': 3, 'uid': uid}
        if tagged and self.manager._enrollment:
            event['enrollment_id'] = self.manager._enrollment['id']
        self.manager.consume(event, age)

    def test_auth_csrf_remote_http_and_no_unconfigured_writes(self):
        self.assertEqual(self.client.get('/manage').status_code, 401)
        self.assertEqual(self.client.get('/manage', headers=self.auth).status_code, 200)
        self.assertEqual(self.client.get('/manage', headers=self.auth,
                                       environ_overrides={'REMOTE_ADDR': '192.0.2.1'}).status_code, 403)
        self.assertEqual(self.client.get('/manage', base_url='https://example.test', headers=self.auth,
                                       environ_overrides={'REMOTE_ADDR': '192.0.2.1'}).status_code, 200)
        for csrf in ('', 'bad', 'non-ascii-é'):
            self.assertEqual(self.client.post('/manage', data={'action': 'check', 'csrf': csrf}, headers=self.auth).status_code, 403)
        self.assertEqual(self.client.post('/manage', data={'action': 'check', 'csrf': self.config.csrf},
                                         headers={**self.auth, 'Origin': 'http://attacker.test'}).status_code, 403)
        self.assertEqual(create_app().test_client().get('/manage').status_code, 503)
        self.assertIsNone(self.manager.next_command())

    def test_login_throttle(self):
        for _ in range(10):
            self.assertEqual(self.manager.authenticate('admin', 'wrong'), 'invalid')
        self.assertEqual(self.manager.authenticate('admin', self.password), 'limited')
        self.now += 61
        self.assertEqual(self.manager.authenticate('admin', self.password), 'ok')

    def test_ordinary_forms_and_escape_labels(self):
        self.arm('<script>test</script>', 'resident')
        self.now += .1
        self.scan()
        html = self.client.get('/manage/cards', headers=self.auth).text
        self.assertNotIn('<script>', html)
        self.assertNotIn('231BB5FA', html)
        self.assertIn('&lt;script&gt;', html)
        self.assertNotIn('<iframe', html)
        self.assertNotIn('type="module"', html)
        self.assertIn('method="post"', html)

    def test_sensor_corrections_persist_and_keep_raw_data(self):
        self.state.on_sensor_event({'type': 'dht', 'ts': 2, 'temp': 20, 'hum': 40})
        response = self.post('calibration', temperature_offset='1.5', humidity_offset='-2', gas_reference='180')
        self.assertEqual(response.status_code, 303)
        data = self.client.get('/api/state', headers=self.auth).json
        self.assertEqual(data['sensors']['temperature']['value'], 20)
        self.assertEqual(data['sensors']['temperature']['corrected_value'], 21.5)
        self.assertEqual(data['presentation']['sensor_cards'][0]['value'], '21.5')
        self.assertIn('diferență +20', data['presentation']['sensor_cards'][2]['detail'])
        restarted = Management(self.state, ManagementConfig.load(self.path), clock=lambda: self.now)
        self.assertEqual(restarted.settings()['gas_reference'], 180)
        self.assertEqual(self.manager.path.stat().st_mode & 0o777, 0o600)
        before = self.manager.settings()
        for fields in (
            {'temperature_offset': 'nan', 'humidity_offset': '0'},
            {'temperature_offset': '11', 'humidity_offset': '0'},
            {'temperature_offset': '0', 'humidity_offset': 'inf'},
            {'temperature_offset': '0', 'humidity_offset': '0', 'gas_reference': '1024'},
        ):
            self.assertEqual(self.post('calibration', **fields).status_code, 400)
        self.assertEqual(self.manager.settings(), before)

    def test_requests_queue_without_calling_transport_and_require_matching_confirmation(self):
        self.assertEqual(self.post('check').status_code, 303)
        self.assertIsNone(self.manager.snapshot()['firmware'])
        self.assertIn('Queued', self.manager.snapshot()['outcome'])
        self.assertEqual(self.confirm_info(), 'INFO')
        self.assertEqual(self.manager.snapshot()['firmware'], 'iot-2')
        values = {'dht_ms': 4000, 'gas_ms': 2000, 'telemetry_ms': 10000}
        self.manager.set_intervals(values)
        command, command_id = self.manager.next_command()
        self.assertEqual(command, 'PARAMS 4000 2000 10000')
        self.manager.delivery(command_id, {'ok': True})
        self.assertEqual(self.manager.snapshot()['observed']['dht_ms'], 2000)
        self.manager.consume({'type': 'info', 'ts': 1, 'id': '0' * 32, 'fw': 'iot-2', **values}, 0)
        self.assertTrue(self.manager.snapshot()['pending'])
        self.now += .1
        self.manager.consume({'type': 'info', 'ts': 1, 'id': command_id, 'fw': 'iot-2', **values}, 0)
        self.assertEqual(self.manager.snapshot()['observed'], values)
        self.assertFalse(self.manager.snapshot()['pending'])
        self.assertGreaterEqual(self.state._link_ttl, 30)

    def test_unsupported_parameters_timeout_unknown_delivery_and_session_reset(self):
        with self.assertRaises(ValueError):
            self.manager.set_intervals({'dht_ms': 2000, 'gas_ms': 1000, 'telemetry_ms': 2000})
        self.manager.check_device()
        self.confirm_info(firmware='iot-1')
        with self.assertRaises(ValueError):
            self.manager.set_intervals({'dht_ms': 2000, 'gas_ms': 1000, 'telemetry_ms': 2000})
        self.manager.check_device()
        self.confirm_info()
        with self.assertRaises(ValueError):
            self.manager.set_intervals({'dht_ms': 1, 'gas_ms': 1000, 'telemetry_ms': 2000})
        self.manager.check_device()
        _, command_id = self.manager.next_command()
        self.manager.delivery(command_id, {'ok': False, 'delivery': 'unknown'})
        self.assertIsNone(self.manager.next_command())
        self.assertIn('uncertain', self.manager.snapshot()['outcome'])
        self.manager.check_device()
        self.manager.next_command()
        self.now += 16
        self.assertIsNone(self.manager.next_command())
        self.assertIn('unconfirmed', self.manager.snapshot()['outcome'])
        self.manager.reset_session()
        self.assertIsNone(self.manager.snapshot()['firmware'])

    def test_rfid_explicit_new_scan_enrollment_role_update_delete_and_persistence(self):
        uid = '231BB5FA'
        self.manager.consume({'type': 'rfid', 'ts': 1, 'uid': uid}, 0)
        self.assertEqual(self.manager.snapshot()['cards'], [])
        self.enable_enrollment()
        self.assertEqual(self.post('enroll', label='Front card', role='resident').status_code, 303)
        self.confirm_enrollment()
        self.scan(uid, age=1)  # received before enrollment
        self.assertEqual(self.manager.snapshot()['cards'], [])
        self.now += .1
        self.scan(uid)
        card = self.manager.snapshot()['cards'][0]
        self.assertEqual(card['role'], 'resident')
        self.assertNotIn(uid.encode(), self.manager.path.read_bytes())
        self.assertNotIn(uid, self.client.get('/api/state', headers=self.auth).text)
        self.assertEqual(self.post('update_card', card_id=str(card['id']), label='Admin card', role='administrator').status_code, 303)
        restarted = Management(self.state, self.config, clock=lambda: self.now)
        self.assertEqual(restarted.snapshot()['cards'][0]['role'], 'administrator')
        self.assertEqual(self.post('delete_card', card_id=str(card['id'])).status_code, 400)
        self.assertEqual(self.post('delete_card', card_id=str(card['id']), confirm_delete='yes').status_code, 303)
        self.assertEqual(self.manager.snapshot()['cards'], [])

    def test_enrollment_expires_cancels_on_disconnect_and_rejects_bad_roles(self):
        with self.assertRaises(ValueError):
            self.manager.enroll('Card', 'operator')
        self.arm('Card', 'resident')
        self.now += 61
        self.manager.consume({'type': 'rfid', 'ts': 1, 'uid': '231BB5FA'}, 0)
        self.assertEqual(self.manager.snapshot()['cards'], [])
        self.state.on_sensor_event({'type': 'gas', 'ts': 1, 'raw': 200})
        self.arm('Card', 'administrator')
        self.manager.reset_session()
        self.assertFalse(self.manager.snapshot()['enrollment_active'])
        self.manager.consume({'type': 'rfid', 'ts': 1, 'uid': '231BB5FA'}, 0)
        self.assertEqual(self.manager.snapshot()['cards'], [])
        self.state.set_connected(False)
        with self.assertRaises(ValueError):
            self.manager.enroll('Card', 'resident')

    def test_initialization_and_private_file_validation(self):
        path = Path(self.temp.name) / 'new.json'
        ManagementConfig.initialize(path, self.password)
        self.assertEqual(path.stat().st_mode & 0o777, 0o600)
        self.assertTrue(ManagementConfig.load(path).secret)
        with self.assertRaises(FileExistsError):
            ManagementConfig.initialize(path, self.password)
        path.chmod(0o644)
        with self.assertRaises(ValueError):
            ManagementConfig.load(path)
        with self.assertRaises(ValueError):
            ManagementConfig.initialize(Path(self.temp.name) / 'bad.json', 'short')
        with self.assertRaises(ValueError):
            ManagementConfig.initialize(Path(self.temp.name) / 'management.sqlite3', self.password)

    def test_worker_sends_commands_and_collects_info_without_hardware(self):
        from core.iot import IoTWorker
        manager = self.manager
        manager.reset_session()
        sent = []
        state = self.state
        class Reader:
            generation = 1
            connected = True
            message = None
            event_age = 0
            event_replayed = True
            count = 0
            def read_event(self):
                self.count += 1
                if self.count == 1:
                    return {'type': 'gas', 'ts': 0, 'raw': 122}
                self.event_replayed = False
                if self.count == 2:
                    return {'type': 'gas', 'ts': 1, 'raw': 123}
                worker.stop()
                return {'type': 'info', 'id': sent[0][1], 'ts': 1, 'fw': 'iot-2',
                        'dht_ms': 2000, 'gas_ms': 1000, 'telemetry_ms': 2000}
            def send(self, command, command_id):
                self.send_count = self.count
                sent.append((command, command_id))
                return {'ok': True}
            def close(self):
                pass
        reader = Reader()
        worker = IoTWorker(state, reader_factory=lambda *a, **k: reader, management=manager)
        worker.start()
        worker.join(2)
        self.assertFalse(worker.is_alive())
        self.assertEqual([cmd for cmd, _ in sent], ['INFO'])
        self.assertEqual(reader.send_count, 2)
        self.assertEqual(manager.snapshot()['firmware'], 'iot-2')
        self.assertEqual(state.snapshot()['sensors']['gas_raw']['value'], 123)

    def test_device_boot_clears_observed_parameters_and_pending_enrollment(self):
        from core.iot import IoTWorker
        self.manager.check_device()
        self.confirm_info()
        self.arm('Card', 'resident')
        class Reader:
            generation = 1
            connected = True
            message = None
            event_age = 0
            def read_event(inner):
                worker.stop()
                return {'type': 'boot', 'ts': 0}
            def close(inner):
                pass
        worker = IoTWorker(self.state, reader_factory=lambda *a, **k: Reader(), management=self.manager)
        worker.start()
        worker.join(2)
        self.assertFalse(worker.is_alive())
        self.assertIsNone(self.manager.snapshot()['firmware'])
        self.assertFalse(self.manager.snapshot()['enrollment_active'])

    def test_admin_card_is_metadata_and_never_authenticates_the_browser(self):
        self.arm('Admin card', 'administrator')
        self.now += .1
        self.scan()
        self.assertEqual(self.manager.snapshot()['cards'][0]['role'], 'administrator')
        self.assertEqual(self.client.get('/manage').status_code, 401)
        self.assertEqual(self.client.post('/api/releu').status_code, 404)

    def test_source_download_is_authenticated_canonical_and_contains_no_provisioning(self):
        from hashlib import sha256
        from io import BytesIO
        from pathlib import Path
        from zipfile import ZipFile
        from core.firmware import SOURCES, ROOT
        self.assertEqual(self.client.get('/manage/firmware/source').status_code, 401)
        response = self.client.get('/manage/firmware/source', headers=self.auth)
        self.assertEqual(response.status_code, 200)
        self.assertIn('no-store', response.headers['Cache-Control'])
        with ZipFile(BytesIO(response.data)) as archive:
            self.assertEqual(set(archive.namelist()), set(SOURCES) | {'SmartHome/README.txt', 'SmartHome/manifest.json'})
            manifest = json.loads(archive.read('SmartHome/manifest.json'))
            for name, path in SOURCES.items():
                self.assertEqual(archive.read(name), (ROOT / path).read_bytes())
                self.assertEqual(manifest['sources'][name], sha256(archive.read(name)).hexdigest())
            self.assertFalse(manifest['contains_credentials'])
            self.assertNotIn('Secrets.h', [Path(name).name for name in archive.namelist()])

    def test_confirmed_sampling_is_durable_and_restored_once_after_handshake(self):
        self.manager.check_device()
        self.confirm_info()
        desired = {'dht_ms': 4000, 'gas_ms': 2000, 'telemetry_ms': 5000}
        self.manager.set_intervals(desired)
        self.confirm_info(desired)
        self.manager = Management(self.state, self.config, clock=lambda: self.now)
        self.assertEqual(self.manager.snapshot()['desired'], desired)
        self.assertIsNone(self.manager.next_command())
        self.manager.check_device()
        self.confirm_info()
        command, command_id = self.manager.next_command()
        self.assertEqual(command, 'PARAMS 4000 2000 5000')
        self.assertTrue(self.manager.snapshot()['operation']['restoring'])
        self.manager.delivery(command_id, {'ok': False, 'delivery': 'unknown'})
        self.assertIsNone(self.manager.next_command())
        self.manager.reset_session(telemetry_lost=True)
        self.assertIsNone(self.manager.next_command())
        self.manager.check_device()
        self.confirm_info()
        self.assertIsNone(self.manager.next_command())
        self.assertEqual(self.manager.snapshot()['desired'], desired)

    def test_unconfirmed_sampling_never_replaces_saved_intent(self):
        self.manager.check_device()
        self.confirm_info()
        desired = {'dht_ms': 4000, 'gas_ms': 2000, 'telemetry_ms': 5000}
        self.manager.set_intervals(desired)
        _, command_id = self.manager.next_command()
        self.manager.delivery(command_id, {'ok': True})
        restarted = Management(self.state, self.config, clock=lambda: self.now)
        self.assertIsNone(restarted.snapshot()['desired'])
        self.now += .1
        self.manager.consume({'type': 'info', 'ts': 2, 'id': command_id, 'fw': 'iot-1', **desired}, 0)
        self.assertIsNone(self.manager.snapshot()['desired'])
        self.assertEqual(self.manager.snapshot()['operation']['status'], 'mismatch')

    def test_delayed_or_unrelated_rfid_cannot_enroll_inside_new_window(self):
        self.arm('New card', 'resident')
        self.now += .1
        self.scan(tagged=False)  # Newly received but could have been captured before arming.
        self.assertEqual(self.manager.snapshot()['cards'], [])
        self.manager.consume({'type': 'rfid', 'ts': 3, 'uid': '231BB5FA', 'enrollment_id': '0' * 32}, 0)
        self.assertEqual(self.manager.snapshot()['cards'], [])
        previous_id = self.manager._enrollment['id']
        self.manager.cancel_enrollment()
        self.arm('Second window', 'administrator')
        self.manager.consume({'type': 'rfid', 'ts': 3, 'uid': '231BB5FA', 'enrollment_id': previous_id}, 0)
        self.assertEqual(self.manager.snapshot()['cards'], [])
        self.scan()
        self.assertEqual(self.manager.snapshot()['cards'][0]['label'], 'Second window')

    def test_correlated_scan_can_confirm_arming_after_lost_ack(self):
        self.enable_enrollment()
        self.manager.enroll('Card', 'resident')
        _, identifier = self.manager.next_command()
        self.manager.delivery(identifier, {'ok': False, 'delivery': 'unknown'})
        self.now += .1
        self.scan()
        self.assertEqual(len(self.manager.snapshot()['cards']), 1)
        self.assertEqual(self.manager.snapshot()['operation']['status'], 'confirmed')

    def test_enrollment_link_requires_a_saved_registry_record(self):
        self.arm('Fixture card', 'resident')
        with self.manager._db() as db:
            db.execute("CREATE TRIGGER reject_fixture_card BEFORE INSERT ON cards "
                       "BEGIN SELECT RAISE(FAIL, 'fixture write failure'); END")
        with self.assertRaises(sqlite3.IntegrityError):
            self.scan()
        snapshot = self.manager.snapshot()
        self.assertEqual(snapshot['cards'], [])
        self.assertIsNone(snapshot['enrolled_card_id'])
        self.assertIn('card was not saved', snapshot['enrollment_message'])

    def test_enrollment_rejects_firmware_without_correlation_support(self):
        self.manager.check_device()
        _, identifier = self.manager.next_command()
        self.now += .1
        self.manager.consume({'type': 'info', 'id': identifier, 'ts': 2, 'fw': 'iot-2',
                              'dht_ms': 2000, 'gas_ms': 1000, 'telemetry_ms': 2000}, 0)
        with self.assertRaises(ValueError):
            self.manager.enroll('Card', 'resident')


if __name__ == '__main__':
    unittest.main()
