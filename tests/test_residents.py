"""Card/PIN and console checks use a synthetic registry and no real reader."""
import base64
import hashlib
import hmac
import json
from pathlib import Path
import tempfile
import unittest
from werkzeug.security import generate_password_hash

from core.management import Management, ManagementConfig
from core.home import HomeEngine
from core.state import StateStore
from Interfata.app import create_app
from test_system_flow import FormToken


class ResidentAccessTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.admin_hash = generate_password_hash('fixture-admin-password', method='pbkdf2:sha256:600000')

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        path = Path(self.temp.name) / 'management.json'
        path.write_text(json.dumps({'password_hash': self.admin_hash, 'secret': '42' * 32}))
        path.chmod(0o600)
        self.now = 100.0
        self.state = StateStore(source='iot', clock=lambda: self.now)
        self.state.set_connected(True)
        self.config = ManagementConfig.load(path)
        self.manager = Management(self.state, self.config, clock=lambda: self.now)
        fingerprint = hmac.new(self.config.secret, b'01020304', hashlib.sha256).hexdigest()
        with self.manager._db() as db:
            self.card_id = db.execute('INSERT INTO cards(fingerprint,label,role) VALUES (?,?,?)',
                                      (fingerprint, 'Fixture resident', 'resident')).lastrowid
        self.pin = '123456'
        self.manager.set_card_pin(self.card_id, self.pin)
        self.home = HomeEngine(self.state, clock=lambda: self.now, arm_delay=0,
                               saved_state=self.manager.load_home_state(), persist=self.manager.save_home_state)
        self.manager.home = self.home
        self.client = create_app(self.state, management=self.manager).test_client()

    def headers(self, pin=None):
        value = base64.b64encode(f'card-{self.card_id}:{pin or self.pin}'.encode()).decode()
        return {'Authorization': 'Basic ' + value}

    def scan(self, *, age=0, tagged=False):
        event = {'type': 'rfid', 'ts': 2, 'uid': '01020304'}
        if tagged:
            event['enrollment_id'] = '0' * 32
        self.manager.consume(event, age)

    def test_both_factors_required_and_admin_management_is_not_granted(self):
        self.assertEqual(self.client.get('/console/account', headers=self.headers()).status_code, 401)
        self.scan(tagged=True)
        self.assertEqual(self.client.get('/console/account', headers=self.headers()).status_code, 401)
        self.scan(age=3)
        self.assertEqual(self.client.get('/console/account', headers=self.headers()).status_code, 401)
        self.scan()
        self.assertEqual(self.client.get('/console/account', headers=self.headers('654321')).status_code, 401)
        response = self.client.get('/console/account?view=basic', headers=self.headers())
        self.assertEqual(response.status_code, 200)
        self.assertIn('Fixture resident', response.text)
        self.assertNotIn('01020304', response.text)
        self.assertNotIn(self.manager.card_credentials(self.card_id)['pin_hash'], response.text)
        self.assertNotIn('<script', response.text)
        self.assertEqual(self.client.get('/manage', headers=self.headers()).status_code, 401)
        self.assertNotIn('Fixture resident', self.client.get('/api/state').text)

    def test_console_requests_use_verified_role_and_keep_physical_door_blocked(self):
        self.scan()
        response = self.client.get('/console/account', headers=self.headers())
        csrf = FormToken(response.text).token
        self.assertEqual(self.client.post('/console/account', data={'action': 'arm'}, headers=self.headers()).status_code, 403)
        response = self.client.post('/console/account', data={'csrf': csrf, 'action': 'arm', 'role': 'administrator'}, headers=self.headers())
        self.assertEqual(response.status_code, 200)
        self.home.tick()
        self.assertEqual(self.home.snapshot()['alarm_state'], 'armed')
        self.assertEqual(self.manager.load_home_state()['security'], 'armed')
        response = self.client.post('/console/account', data={'csrf': csrf, 'action': 'door'}, headers=self.headers())
        self.assertEqual(response.status_code, 200)
        self.home.tick()
        self.assertEqual(self.home.snapshot()['actions'][-1]['status'], 'blocked')
        response = self.client.get('/console/account', headers=self.headers())
        self.assertIn('Blocată', response.text)
        response = self.client.post('/console/account', data={'csrf': csrf, 'action': 'reset_gas'}, headers=self.headers())
        self.assertEqual(response.status_code, 400)

    def test_logout_expiry_pin_change_and_deletion_revoke_access(self):
        self.scan()
        response = self.client.get('/console/account', headers=self.headers())
        csrf = FormToken(response.text).token
        self.now += 70  # A verified console session outlasts its initial scan window.
        self.assertEqual(self.client.get('/console/account', headers=self.headers()).status_code, 200)
        self.assertEqual(self.client.post('/console/account', data={'csrf': csrf, 'action': 'logout'}, headers=self.headers()).status_code, 303)
        self.assertEqual(self.client.get('/console/account', headers=self.headers()).status_code, 401)
        self.scan()
        response = self.client.get('/console/account', headers=self.headers())
        csrf = FormToken(response.text).token
        response = self.client.post('/console/account', data={'csrf': csrf, 'action': 'pin', 'pin': '654321', 'confirm_pin': '654321'}, headers=self.headers())
        self.assertEqual(response.status_code, 200)
        self.assertIn('PIN-ul a fost schimbat', response.text)
        self.assertEqual(self.client.get('/console/account', headers=self.headers()).status_code, 401)
        self.scan()
        self.assertEqual(self.client.get('/console/account', headers=self.headers('654321')).status_code, 200)
        self.now += 901
        self.assertEqual(self.client.get('/console/account', headers=self.headers('654321')).status_code, 401)
        self.scan()
        self.assertEqual(self.client.get('/console/account', headers=self.headers('654321')).status_code, 200)
        self.manager.delete_card(self.card_id)
        self.assertEqual(self.client.get('/console/account', headers=self.headers('654321')).status_code, 401)

    def test_pin_and_role_updates_are_private_and_no_pin_is_stored_in_plaintext(self):
        with self.assertRaises(ValueError):
            self.manager.set_card_pin(self.card_id, '12')
        credentials = self.manager.card_credentials(self.card_id)
        self.assertNotEqual(credentials['pin_hash'], self.pin)
        self.assertFalse('pin_hash' in self.manager.snapshot()['cards'][0])
        self.scan()
        self.assertEqual(self.client.get('/console/account', headers=self.headers()).status_code, 200)
        self.manager.update_card(self.card_id, 'Updated label', 'administrator')
        response = self.client.get('/console/account', headers=self.headers())
        self.assertIn('Updated label', response.text)
        self.assertEqual(self.client.get('/manage', headers=self.headers()).status_code, 401)
        csrf = FormToken(response.text).token
        self.home.consume({'type': 'gas', 'ts': 1000, 'sample_ts': 1000, 'raw': 200}, 0)
        self.home.gas.state = 'alert'
        response = self.client.post('/console/account', data={'csrf': csrf, 'action': 'reset_gas'}, headers=self.headers())
        self.assertEqual(response.status_code, 200)
        self.home.tick()
        self.assertEqual(self.home.snapshot()['gas_state'], 'observing')


if __name__ == '__main__':
    unittest.main()
