"""Automation, notification and emergency pages with fake contacts; no network."""
import base64
import hashlib
import hmac
import json
from pathlib import Path
import tempfile
import unittest

from werkzeug.security import generate_password_hash

from core.home import HomeEngine
from core.management import Management, ManagementConfig
from core.state import StateStore
from Interfata.app import create_app
from test_automation import RecordingNotifier
from test_system_flow import FormToken


class RunningNotifier(RecordingNotifier):
    def is_alive(self):
        return True

    def test(self):
        self.sent.append({'kind': 'test'})
        return True

    def snapshot(self):
        return {'channels': {'webhook': {'channel': 'webhook', 'kind': 'test', 'importance': 'high',
                                         'status': 'failed', 'detail': 'HTTP 503', 'time': '2026-12-11T12:00:00+00:00'},
                             'email': None}, 'recent': [], 'queued': 0, 'dropped': 0}


class AutomationWebTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.password = 'test-only-admin-password'
        cls.password_hash = generate_password_hash(cls.password, method='pbkdf2:sha256:600000')

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        path = Path(self.temp.name) / 'management.json'
        path.write_text(json.dumps({'password_hash': self.password_hash, 'secret': '42' * 32}))
        path.chmod(0o600)
        self.now = 100.0
        self.state = StateStore(source='iot', clock=lambda: self.now)
        self.state.set_connected(True)
        self.config = ManagementConfig.load(path)
        self.manager = Management(self.state, self.config, clock=lambda: self.now)
        self.notifier = RunningNotifier()
        self.home = HomeEngine(self.state, clock=lambda: self.now, notifier=self.notifier,
                               automation=self.manager.automation_settings())
        self.manager.home, self.manager.notifier = self.home, self.notifier
        self.client = create_app(self.state, management=self.manager).test_client()
        self.auth = {'Authorization': 'Basic ' + base64.b64encode(f'admin:{self.password}'.encode()).decode()}

    def post(self, url, **fields):
        return self.client.post(url, data={'csrf': self.config.csrf, **fields}, headers=self.auth)

    def test_automation_settings_page_saves_and_applies(self):
        for view in ('modern', 'basic'):
            response = self.client.get(f'/manage/automation?view={view}', headers=self.auth)
            self.assertEqual(response.status_code, 200)
            self.assertIn('Termostat', response.text)
            self.assertIn('Semnal de ajutor', response.text)
            self.assertNotIn('<script', response.text)
        self.assertEqual(self.client.get('/manage/automation').status_code, 401)
        self.assertEqual(self.client.post('/manage/automation', data={'action': 'automation'}, headers=self.auth).status_code, 403)
        response = self.post('/manage/automation', action='automation', thermostat_enabled='on', heat_below='21',
                             cool_above='25', hysteresis='0.5', occupancy_minutes='45', away_requires_alarm='on',
                             lights_enabled='on', lights_off_minutes='2', gestures_enabled='on',
                             emergency_gesture='Victory', lights_off_gesture='Thumb Down')
        self.assertEqual(response.status_code, 303)
        saved = self.manager.automation_settings()
        self.assertEqual((saved['heat_below'], saved['occupancy_minutes'], saved['emergency_gesture']), (21.0, 45, 'Victory'))
        self.assertTrue(saved['away_requires_alarm'])
        self.assertEqual(self.home.settings, saved)
        response = self.post('/manage/automation', action='automation', heat_below='24', cool_above='25',
                             hysteresis='0.5', occupancy_minutes='30', lights_off_minutes='5',
                             emergency_gesture='signal_for_help', lights_off_gesture='Closed Fist')
        self.assertEqual(response.status_code, 400)
        self.assertEqual(self.manager.automation_settings(), saved)

    def test_notification_contacts_never_echo_secrets(self):
        response = self.post('/manage/notifications', action='test_notification')
        self.assertEqual(response.status_code, 400)
        self.assertIn('webhook', response.text)
        response = self.post('/manage/notifications', action='notifications', language='ro',
                             webhook_url='https://hooks.example.org/hearth/secret-token', webhook_low='on',
                             email_enabled='on', email_to='family@example.org, nurse@example.org',
                             email_from='hearth@example.org', smtp_host='smtp.example.org', smtp_port='587',
                             smtp_security='starttls', smtp_username='hearth@example.org',
                             smtp_password='app-password-fixture')
        self.assertEqual(response.status_code, 303)
        stored = self.manager.notification_settings()
        self.assertEqual(stored['email_to'], ['family@example.org', 'nurse@example.org'])
        self.assertEqual(stored['smtp_password'], 'app-password-fixture')
        for view in ('modern', 'basic'):
            page = self.client.get(f'/manage/notifications?view={view}', headers=self.auth).text
            self.assertNotIn('secret-token', page)
            self.assertNotIn('app-password-fixture', page)
            self.assertIn('https://hooks.example.org/…', page)
            self.assertIn('HTTP 503', page)
        # Saving again with blank secret fields keeps both secrets.
        self.post('/manage/notifications', action='notifications', language='en', email_enabled='on',
                  email_to='family@example.org', email_from='hearth@example.org', smtp_host='smtp.example.org',
                  smtp_port='587', smtp_security='starttls')
        stored = self.manager.notification_settings()
        self.assertEqual((stored['webhook_url'], stored['smtp_password'], stored['language']),
                         ('https://hooks.example.org/hearth/secret-token', 'app-password-fixture', 'en'))
        self.assertEqual(self.post('/manage/notifications', action='test_notification').status_code, 303)
        self.assertEqual(self.notifier.sent[-1]['kind'], 'test')
        response = self.post('/manage/notifications', action='notifications', webhook_url='http://hooks.example.org/x')
        self.assertEqual(response.status_code, 400)

    def test_household_emergency_lights_and_parameters(self):
        page = self.client.get('/manage/security', headers=self.auth).text
        self.assertIn('Prag ridicat pentru gaz (ADC brut)', page)
        response = self.post('/manage/security', action='household', operation='emergency')
        self.assertEqual(response.status_code, 303)
        self.assertEqual(self.notifier.sent[-1]['kind'], 'emergency_help')
        page = self.client.get(response.headers['Location'], headers=self.auth).text
        self.assertIn('nu este configurat niciun webhook', page)  # honest: no contacts configured
        self.assertIn('S-a cerut ajutor', page)
        self.post('/manage/security', action='household', operation='lights_on')
        self.home.tick()
        self.assertEqual(self.home.snapshot()['lights']['state'], 'on')
        self.post('/manage/security', action='household', operation='acknowledge')
        self.home.tick()
        self.assertEqual(self.notifier.sent[-1]['kind'], 'emergency_acknowledged')

    def test_overview_and_api_show_household_cards(self):
        self.home.tick()
        page = self.client.get('/', headers=self.auth).text
        for text in ('Locuință și automatizări', 'Termostat', 'Prezență acasă', 'Semnal de urgență'):
            self.assertIn(text, page)
        basic = self.client.get('/?view=basic', headers=self.auth).text
        self.assertIn('Termostat', basic)
        cards = self.client.get('/api/state', headers=self.auth).get_json()['presentation']['household_cards']
        self.assertEqual([card['id'] for card in cards],
                         ['emergency', 'household_alarm', 'occupancy', 'thermostat', 'lights'])

    def test_resident_can_request_help_and_lights_without_management_access(self):
        fingerprint = hmac.new(self.config.secret, b'01020304', hashlib.sha256).hexdigest()
        with self.manager._db() as db:
            card_id = db.execute('INSERT INTO cards(fingerprint,label,role) VALUES (?,?,?)',
                                 (fingerprint, 'Fixture resident', 'resident')).lastrowid
        self.manager.set_card_pin(card_id, '123456')
        self.manager.consume({'type': 'rfid', 'ts': 2, 'uid': '01020304'}, 0)
        headers = {'Authorization': 'Basic ' + base64.b64encode(f'card-{card_id}:123456'.encode()).decode()}
        page = self.client.get('/console/account?view=basic', headers=headers)
        self.assertIn('Am nevoie de ajutor acum', page.text)
        csrf = FormToken(page.text).token
        response = self.client.post('/console/account', data={'csrf': csrf, 'action': 'emergency'}, headers=headers)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.notifier.sent[-1]['kind'], 'emergency_help')
        self.assertEqual(self.notifier.sent[-1]['data'], {'source': 'resident'})
        self.assertNotIn('Fixture resident', json.dumps(self.notifier.sent))
        response = self.client.post('/console/account', data={'csrf': csrf, 'action': 'lights_off'}, headers=headers)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.client.get('/manage/automation', headers=headers).status_code, 401)


if __name__ == '__main__':
    unittest.main()
