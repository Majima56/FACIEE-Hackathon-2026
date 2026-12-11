"""RC authentication regression: one registry, no card-only or public real data."""
import base64
import json
from html.parser import HTMLParser
from pathlib import Path
import tempfile
import unittest
from werkzeug.security import generate_password_hash

from core.management import Management, ManagementConfig
from core.state import StateStore
from Interfata.app import create_app
from Interfata.auth import COOKIE_NAME
from Interfata.setup import create_setup_app


class FormToken(HTMLParser):
    def __init__(self, html):
        super().__init__()
        self.token = None
        self.feed(html)
    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == 'input' and attrs.get('name') == 'csrf':
            self.token = attrs.get('value')


class AuthTests(unittest.TestCase):
    password = 'fixture-admin-password'

    @classmethod
    def setUpClass(cls):
        cls.password_hash = generate_password_hash(cls.password, method='pbkdf2:sha256:600000')

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / 'management.json'
        self.path.write_text(json.dumps({'password_hash': self.password_hash, 'secret': '42' * 32}))
        self.path.chmod(0o600)
        self.state = StateStore(source='iot')
        self.manager = Management(self.state, ManagementConfig.load(self.path))
        with self.manager._db() as db:
            self.card_id = db.execute('INSERT INTO cards(fingerprint,label,role) VALUES (?,?,?)', ('f' * 64, 'Resident fixture', 'resident')).lastrowid
        self.manager.set_card_pin(self.card_id, '123456')
        self.app = create_app(self.state, management=self.manager)
        self.client = self.app.test_client()

    def login(self, name='admin', password=None, **kwargs):
        token = FormToken(self.client.get('/login', **kwargs).text).token
        return self.client.post('/login', data={'name': name, 'password': password or self.password, 'csrf': token}, **kwargs)

    def test_private_data_gated(self):
        self.assertEqual(self.client.get('/').status_code, 302)
        self.assertEqual(self.client.get('/system').status_code, 302)
        self.assertEqual(self.client.get('/history').status_code, 302)
        for path in ('/api/state', '/api/history', '/manage'):
            self.assertEqual(self.client.get(path).status_code, 401)
        self.assertEqual(create_app().test_client().get('/api/state').status_code, 503)
        self.assertEqual(create_app(StateStore(demo=True)).test_client().get('/api/state').status_code, 200)
        self.assertEqual(create_app(StateStore(demo=True)).test_client().get('/api/state', base_url='https://example.test', environ_overrides={'REMOTE_ADDR':'10.0.0.5'}).status_code, 503)

    def test_admin_cookie_and_logout(self):
        self.assertEqual(self.client.post('/login', data={'name':'admin','password':self.password}).status_code, 403)
        response = self.login()
        self.assertEqual(response.status_code, 303)
        cookie = response.headers.getlist('Set-Cookie')[-1]
        for attribute in (COOKIE_NAME, 'HttpOnly', 'SameSite=Strict'):
            self.assertIn(attribute, cookie)
        self.assertEqual(self.client.get('/api/state').status_code, 200)
        self.assertEqual(self.client.get('/manage').status_code, 200)
        self.assertEqual(self.client.post('/logout').status_code, 403)
        token = FormToken(self.client.get('/').text).token
        self.assertEqual(self.client.post('/logout', data={'csrf':token}).status_code, 303)
        self.assertEqual(self.client.get('/api/state').status_code, 401)

    def test_resident_console_link_warns_signed_in_caretaker(self):
        note = 'signs you out as caretaker'
        self.assertNotIn(note, self.client.get('/login?view=modern&lang=en').text)
        self.login()
        html = self.client.get('/?view=modern&lang=en').text
        self.assertIn('nav-switch', html)
        self.assertIn(note, html)
        self.assertIn('te deconectează ca îngrijitor', self.client.get('/?view=modern&lang=ro').text)

    def test_remote_requires_tls_and_admin_password(self):
        remote = {'REMOTE_ADDR':'10.0.0.5'}
        self.assertEqual(self.client.get('/login', base_url='http://example.test', environ_overrides=remote).status_code, 403)
        response = self.login(base_url='https://example.test', environ_overrides=remote)
        self.assertEqual(response.status_code, 303)
        self.assertIn('Secure', response.headers.getlist('Set-Cookie')[-1])
        self.assertEqual(self.client.get('/api/state', base_url='https://example.test', environ_overrides=remote).status_code, 200)

    def test_opt_in_lan_http_checks_peer_host_and_credentials(self):
        self.app.config['ALLOW_LAN_HTTP'] = True
        lan = {'base_url': 'http://192.168.10.2:5000', 'environ_overrides': {'REMOTE_ADDR': '192.168.10.3'}}
        self.assertEqual(self.client.get('/api/state', **lan).status_code, 401)
        self.assertEqual(self.login('caretaker', **lan).status_code, 303)
        self.assertEqual(self.client.get('/manage', **lan).status_code, 200)
        for host, peer in (('example.test', '192.168.10.3'), ('192.168.10.2', '8.8.8.8')):
            self.assertEqual(self.client.get('/login', base_url=f'http://{host}',
                            environ_overrides={'REMOTE_ADDR': peer},
                            headers={'X-Forwarded-Proto': 'https'}).status_code, 403)

    def test_native_basic_fallback(self):
        headers = {'User-Agent':'Dillo/3.0.5'}
        response = self.client.get('/?view=basic', headers=headers)
        self.assertEqual(response.status_code, 401)
        self.assertIn('Basic', response.headers['WWW-Authenticate'])
        self.assertEqual(self.client.get('/?view=basic', headers=headers, auth=('admin',self.password)).status_code, 200)

    def test_caretaker_username_uses_existing_credentials_and_permissions(self):
        login = self.client.get('/login')
        self.assertEqual(login.headers['Referrer-Policy'], 'same-origin')
        data = {'name': 'caretaker', 'password': self.password, 'csrf': FormToken(login.text).token}
        self.assertEqual(self.client.post('/login', data=data, headers={'Origin': 'http://example.test'}).status_code, 403)
        self.assertEqual(self.client.post('/login', data=data, headers={'Origin': 'http://localhost'}).status_code, 303)
        cards = self.client.get('/manage/cards')
        self.assertEqual(cards.status_code, 200)
        self.assertIn('Îngrijitor', cards.text)
        self.assertNotIn('>Administrator<', cards.text)

    def test_resident_requires_scan_plus_pin_and_cannot_manage(self):
        name = f'card-{self.card_id}'
        self.assertEqual(self.login(name, '123456').status_code, 401)
        self.manager.residents.observe(self.card_id, self.manager.clock())
        self.assertEqual(self.login(name, '999999').status_code, 401)
        self.assertEqual(self.login(name, '123456').status_code, 303)
        self.assertEqual(self.client.get('/api/state').status_code, 200)
        self.assertEqual(self.client.get('/console/account').status_code, 200)
        self.assertEqual(self.client.get('/manage').status_code, 401)
        self.manager.set_card_pin(self.card_id, '654321')
        self.assertEqual(self.client.get('/api/state').status_code, 401)
        self.assertEqual(self.login(name, '654321').status_code, 401)

    def test_resident_cookie_revoked_on_console_logout(self):
        self.manager.residents.observe(self.card_id, self.manager.clock())
        self.assertEqual(self.login(f'card-{self.card_id}', '123456').status_code, 303)
        page = self.client.get('/console/account')
        # The console CSRF token is independent of the global logout form.
        csrf = FormToken(page.text).token
        self.assertEqual(self.client.post('/console/account', data={'action':'logout','csrf':csrf}).status_code, 303)
        self.assertEqual(self.client.get('/api/state').status_code, 401)

    def test_admin_rate_limited(self):
        for _ in range(10):
            self.assertEqual(self.login(password='wrong').status_code, 401)
        self.assertEqual(self.login().status_code, 429)

    def test_remote_card_requires_https_and_a_fresh_scan(self):
        name = f'card-{self.card_id}'
        remote = {'REMOTE_ADDR': '10.0.0.5'}
        https = 'https://example.test'
        self.assertEqual(self.login(name, '123456', base_url=https, environ_overrides=remote).status_code, 401)
        self.manager.residents.observe(self.card_id, self.manager.clock())
        self.assertEqual(self.client.get('/console/account', base_url='http://example.test', environ_overrides=remote,
                                         auth=(name, '123456')).status_code, 403)
        self.assertEqual(self.login(name, '123456', base_url=https, environ_overrides=remote).status_code, 303)
        self.assertEqual(self.client.get('/console/account', base_url=https, environ_overrides=remote).status_code, 200)
        self.assertEqual(self.client.get('/manage', base_url=https, environ_overrides=remote).status_code, 401)


class SetupTests(unittest.TestCase):
    def test_explicit_bootstrap_cannot_overwrite_and_uses_same_config(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'management.json'
            client = create_setup_app(path, 'test-bootstrap-code').test_client()
            data = {'code':'test-bootstrap-code','password':'test-only-password','confirm':'test-only-password'}
            self.assertEqual(client.post('/setup', data=dict(data, code='wrong')).status_code, 403)
            self.assertFalse(path.exists())
            self.assertEqual(client.post('/setup', data=data, base_url='https://example.test', environ_overrides={'REMOTE_ADDR':'10.0.0.5'}).status_code, 403)
            self.assertEqual(client.post('/setup', data=data).status_code, 200)
            before = path.read_bytes()
            self.assertEqual(client.post('/setup', data=data).status_code, 409)
            self.assertEqual(path.read_bytes(), before)
            self.assertEqual(path.stat().st_mode & 0o777, 0o600)
            self.assertNotIn(b'test-only-password', before)
            self.assertIsNotNone(ManagementConfig.load(path))


if __name__ == '__main__':
    unittest.main()
