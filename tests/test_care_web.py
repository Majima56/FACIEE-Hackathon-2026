"""Care alert and door/light pages: ordinary forms, CSRF, validation; no hardware."""
import base64
import json
from pathlib import Path
import tempfile
import unittest

from werkzeug.security import generate_password_hash

from actions.outputs import OutputController
from core.home import HomeEngine
from core.management import Management, ManagementConfig
from core.state import StateStore
from Interfata.app import create_app


class CareWebTests(unittest.TestCase):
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
        self.outputs = OutputController(self.manager.output_settings('mega-1'), clock=lambda: self.now)
        self.home = HomeEngine(self.state, clock=lambda: self.now, outputs=self.outputs,
                               care=self.manager.care_settings())
        self.manager.home, self.manager.outputs = self.home, self.outputs
        self.client = create_app(self.state, management=self.manager).test_client()
        self.auth = {'Authorization': 'Basic ' + base64.b64encode(f'admin:{self.password}'.encode()).decode()}

    def post(self, url, **fields):
        return self.client.post(url, data={'csrf': self.config.csrf, **fields}, headers=self.auth)

    def test_pages_need_caretaker_login_and_csrf(self):
        for url in ('/manage/care', '/manage/outputs'):
            self.assertEqual(self.client.get(url).status_code, 401)
            response = self.client.post(url, data={'action': 'care'}, headers=self.auth)
            self.assertIn(response.status_code, (400, 403))
            page = self.client.get(url + '?view=basic', headers=self.auth)
            self.assertEqual(page.status_code, 200)
            self.assertNotIn('<script', page.text)

    def test_care_settings_save_and_apply(self):
        response = self.post('/manage/care', action='care', stroke_enabled='on', seizure_enabled='on',
                             wake_time='07:30', bed_time='22:00', wake_grace_minutes='45', bathroom_source='camera',
                             bathroom_minutes='20', catatonia_minutes='10', unconscious_seconds='60',
                             seizure_seconds='15', stroke_seconds='60')
        self.assertEqual(response.status_code, 303)
        self.assertEqual(self.manager.care_settings()['wake_time'], '07:30')
        self.assertFalse(self.manager.care_settings()['fall_enabled'])
        self.assertEqual(self.home.care_needs(), {'face': True, 'rhythm': True})
        page = self.client.get('/manage/care?lang=en', headers=self.auth)
        self.assertIn('needed sensor is not available', page.text)
        bad = self.post('/manage/care', action='care', wake_time='7', bed_time='22:00', wake_grace_minutes='45',
                        bathroom_source='pir', bathroom_minutes='20', catatonia_minutes='10',
                        unconscious_seconds='60', seizure_seconds='15', stroke_seconds='60')
        self.assertEqual(bad.status_code, 400)
        self.assertEqual(self.manager.care_settings()['wake_time'], '07:30')

    def test_outputs_are_configured_per_module_and_pin(self):
        self.assertEqual(self.manager.output_settings('mega-1')['modules'], ['mega-1'])
        self.assertEqual(self.post('/manage/outputs', action='add_module', module='mega-2').status_code, 303)
        refused = self.post('/manage/outputs', action='save_output', name='Front door', kind='door',
                            module='mega-1', pin='22', enabled='on', open_ms='3000', card='on')
        self.assertEqual(refused.status_code, 400)
        self.assertIn('Front door', refused.text)
        ok = self.post('/manage/outputs', action='save_output', name='Front door', kind='door',
                       module='mega-1', pin='22', enabled='on', open_ms='3000', console='on')
        self.assertEqual(ok.status_code, 303)
        self.post('/manage/outputs', action='save_output', name='Hall light', kind='light',
                  module='mega-2', pin='23', enabled='on', alert='on')
        saved = self.manager.output_settings()
        self.assertEqual([(o['name'], o['module'], o['pin']) for o in saved['outputs']],
                         [('Front door', 'mega-1', 22), ('Hall light', 'mega-2', 23)])
        self.assertEqual(self.outputs.snapshot()['settings']['outputs'], saved['outputs'])
        self.assertEqual(self.post('/manage/outputs', action='remove_module', module='mega-2').status_code, 400)
        self.post('/manage/outputs', action='light_alert', enabled='on', event_intrusion_alert='on', seconds='30')
        self.assertEqual(self.manager.output_settings()['light_alert']['events'], ['intrusion_alert'])

    def test_test_button_queues_only_for_a_connected_module(self):
        self.post('/manage/outputs', action='save_output', name='Front door', kind='door',
                  module='mega-1', pin='22', enabled='on', open_ms='1000', console='on')
        door = self.manager.output_settings()['outputs'][0]
        refused = self.post('/manage/outputs', action='test_output', id=door['id'], test='open')
        self.assertEqual(refused.status_code, 400)
        self.outputs.attach('mega-1')
        self.outputs.consume({'type': 'info', 'outputs': '22'}, 'mega-1')
        self.assertEqual(self.post('/manage/outputs', action='test_output', id=door['id'], test='open').status_code, 303)
        self.assertEqual(self.outputs.next_command('mega-1')[0], 'PULSE 22 1000 0 1')
        page = self.client.get('/manage/outputs?lang=en', headers=self.auth)
        self.assertIn('Sent, waiting for the Arduino', page.text)
        edit = self.client.get(f'/manage/outputs?lang=en&edit={door["id"]}', headers=self.auth)
        self.assertIn('Edit output', edit.text)

    def test_romanian_pages_have_translations(self):
        for url in ('/manage/care', '/manage/outputs'):
            page = self.client.get(url + '?lang=ro', headers=self.auth)
            self.assertEqual(page.status_code, 200)


if __name__ == '__main__':
    unittest.main()
