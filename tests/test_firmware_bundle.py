"""Per-OS firmware bundles, firmware credentials and their System page flow (fake keys only)."""
import base64
import importlib.util
import io
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import unittest
from zipfile import ZipFile

from werkzeug.security import generate_password_hash

from core.firmware import (CLI_CHECKSUMS, TARGETS, firmware_bundle, load_credentials, secrets_header,
                           validate_credentials)
from core.management import Management, ManagementConfig
from core.paths import ARDUINO_INSTALLER
from core.state import StateStore
from Interfata.app import create_app

FAKE = {'ssid': 'Test-Net', 'wifi_password': 'fake "pass" \\ 123', 'identity': 'esp8266-01',
        'psk': '0123456789abcdef0123456789abcdef'}


def entries(buffer):
    with ZipFile(buffer) as archive:
        return {info.filename.split('/', 1)[1]: (archive.read(info), info.external_attr >> 16)
                for info in archive.infolist()}


def store_module():
    spec = importlib.util.spec_from_file_location('store_credentials', ARDUINO_INSTALLER / 'store_credentials.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class BundleTests(unittest.TestCase):
    def test_each_bundle_has_its_launcher_tool_instructions_and_no_keys(self):
        launchers = {'windows': 'Install-Arduino.bat', 'linux': 'Install-Arduino.sh', 'macos': 'Install-Arduino.command'}
        for target in TARGETS:
            for language in ('ro', 'en'):
                files = entries(firmware_bundle(target, language=language))
                self.assertIn(launchers[target], files)
                self.assertNotIn('SmartHome/Secrets.h', files)
                for name in ('SmartHome/SmartHome.ino', 'SmartHome/Command.h', 'SmartHome/IoTLink.h',
                             'CITESTE-MA.txt', 'README.txt', 'manifest.json'):
                    self.assertIn(name, files)
                manifest = json.loads(files['manifest.json'][0])
                self.assertFalse(manifest['contains_credentials'])
                self.assertEqual(manifest['operating_system'], target)
                for name, (data, mode) in files.items():
                    text = data.decode('utf-8')
                    self.assertIsNone(re.search(r'@@[A-Z_]+@@', text), name)
                    self.assertIsNone(re.search(r'^\{(windows|linux|macos|credentials|nocredentials)\}', text, re.M), name)
                readme = files['CITESTE-MA.txt'][0].decode()
                self.assertIn('NU CONTINE CHEILE', readme)
                self.assertIn(TARGETS[target], readme)
                for other in set(launchers.values()) - {launchers[target]}:
                    self.assertNotIn(other, files)

    def test_unix_scripts_are_executable_and_windows_files_use_crlf(self):
        files = entries(firmware_bundle('linux'))
        self.assertEqual(files['tools/install.sh'][1] & 0o777, 0o755)
        self.assertEqual(files['Install-Arduino.sh'][1] & 0o777, 0o755)
        script = files['tools/install.sh'][0].decode()
        self.assertIn('arduino-cli_1.6.0_Linux_64bit.tar.gz) EXPECTED=' + CLI_CHECKSUMS['arduino-cli_1.6.0_Linux_64bit.tar.gz'], script)
        self.assertNotIn('Windows_64bit', script)
        windows = entries(firmware_bundle('windows'))
        for name in ('Install-Arduino.bat', 'tools/install.ps1', 'README.txt'):
            data = windows[name][0]
            self.assertEqual(data.count(b'\n'), data.count(b'\r\n'), name)
        self.assertIn(CLI_CHECKSUMS['arduino-cli_1.6.0_Windows_64bit.zip'], windows['tools/install.ps1'][0].decode())

    @unittest.skipUnless(shutil.which('bash'), 'bash not installed')
    def test_shell_script_parses(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'install.sh'
            path.write_bytes(entries(firmware_bundle('macos'))['tools/install.sh'][0])
            self.assertEqual(subprocess.run(['bash', '-n', str(path)]).returncode, 0)

    def test_credentials_become_a_private_escaped_header(self):
        files = entries(firmware_bundle('linux', credentials=FAKE))
        header, mode = files['SmartHome/Secrets.h']
        self.assertEqual(mode & 0o777, 0o600)
        self.assertIn(b'#define IOT_WIFI_PASSWORD "fake \\"pass\\" \\\\ 123"', header)
        self.assertTrue(json.loads(files['manifest.json'][0])['contains_credentials'])
        self.assertNotIn('SmartHome/Secrets.h', json.loads(files['manifest.json'][0])['sources'])
        self.assertIn('CONTINE CHEILE', files['CITESTE-MA.txt'][0].decode())
        self.assertEqual(secrets_header(FAKE), header)

    def test_invalid_credentials_are_refused_without_echoing_them(self):
        for change in ({'psk': 'ABC'}, {'wifi_password': 'short'}, {'ssid': ''}, {'identity': 'a b'},
                       {'wifi_password': 'tab\tinside-pass'}):
            with self.assertRaises(ValueError) as caught:
                validate_credentials(dict(FAKE, **change))
            for value in change.values():
                if value:
                    self.assertNotIn(value, str(caught.exception))

    def test_credential_file_must_be_private(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'firmware-credentials.json'
            path.write_text(json.dumps(FAKE))
            path.chmod(0o644)
            with self.assertRaises(ValueError):
                load_credentials(path)
            path.chmod(0o600)
            self.assertEqual(load_credentials(path), FAKE)


class StoreCredentialsTests(unittest.TestCase):
    def setUp(self):
        self.module = store_module()
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.folder = Path(self.temp.name)

    def test_reads_only_the_chosen_identity_from_the_broker_file(self):
        psk = self.folder / 'psk'
        psk.write_text('test-controller:' + 'ab' * 16 + '\nesp8266-01:' + FAKE['psk'].encode().hex() + '\n')
        self.assertEqual(self.module.device_psk(psk, 'esp8266-01'), FAKE['psk'])
        with self.assertRaises(SystemExit):
            self.module.device_psk(psk, 'missing-device')

    def test_hostapd_values_and_private_directory_check(self):
        conf = self.folder / 'hostapd.conf'
        conf.write_text('interface=wlan0\nssid=Test-Net\nwpa_passphrase=fake-passphrase\n')
        self.assertEqual(self.module.hostapd_values(conf), ('Test-Net', 'fake-passphrase'))
        config = self.folder / 'management.json'
        config.write_text('{}')
        self.folder.chmod(0o755)
        with self.assertRaises(SystemExit):
            self.module.target_path(config)
        self.folder.chmod(0o700)
        path, uid, _ = self.module.target_path(config)
        self.assertEqual((path.name, uid), ('firmware-credentials.json', os.getuid()))


class FirmwareWebTests(unittest.TestCase):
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
        self.recorded = []
        self.state = StateStore(source='iot', observers=(lambda **fields: self.recorded.append(fields),))
        self.config = ManagementConfig.load(path)
        self.manager = Management(self.state, self.config)
        self.client = create_app(self.state, management=self.manager).test_client()
        self.auth = {'Authorization': 'Basic ' + base64.b64encode(f'admin:{self.password}'.encode()).decode()}

    def store(self):
        path = self.manager.firmware_credentials_path
        path.write_text(json.dumps(FAKE))
        path.chmod(0o600)

    def download(self, **fields):
        return self.client.post('/manage/firmware/source?lang=en',
                                data={'csrf': self.config.csrf, **fields}, headers=self.auth)

    def test_bundles_without_credentials_need_a_caretaker(self):
        self.assertEqual(self.client.get('/manage/firmware/source?os=linux').status_code, 401)
        response = self.client.get('/manage/firmware/source?os=linux', headers=self.auth)
        self.assertEqual(response.status_code, 200)
        self.assertIn('hearth-berry-arduino-linux.zip', response.headers['Content-Disposition'])
        self.assertNotIn('SmartHome/Secrets.h', entries(io.BytesIO(response.data)))
        self.assertEqual(self.client.get('/manage/firmware/source?os=dos', headers=self.auth).status_code, 404)
        self.assertEqual(self.client.get('/manage/firmware/source', headers=self.auth).status_code, 200)

    def test_system_page_offers_the_command_until_credentials_are_stored(self):
        page = self.client.get('/system?lang=en&view=basic', headers=self.auth).text
        self.assertIn('Download for Windows 10/11', page)
        self.assertIn('store_credentials.py --management-config', page)
        self.assertNotIn('Download bundle with credentials', page)
        self.store()
        page = self.client.get('/system?lang=en&view=basic', headers=self.auth).text
        self.assertIn('Download bundle with credentials', page)
        self.assertNotIn('<script', page.split('id="firmware"')[1])

    def test_credentials_need_the_password_again_and_are_recorded(self):
        self.store()
        refused = self.download(os='windows', password='wrong-password')
        self.assertEqual(refused.status_code, 303)
        self.assertIn('firmware_error=password', refused.headers['Location'])
        self.assertIn('Incorrect caretaker password', self.client.get(refused.headers['Location'], headers=self.auth).text)
        self.assertFalse(any(r.get('kind') == 'security' for r in self.recorded))
        response = self.download(os='windows', password=self.password)
        self.assertEqual(response.status_code, 200)
        self.assertIn('no-store', response.headers['Cache-Control'])
        self.assertIn('with-credentials', response.headers['Content-Disposition'])
        self.assertIn(b'IOT_PSK "' + FAKE['psk'].encode(), entries(io.BytesIO(response.data))['SmartHome/Secrets.h'][0])
        self.assertEqual([r for r in self.recorded if r.get('kind') == 'security'],
                         [{'kind': 'security', 'key': 'firmware_credentials', 'value': 'downloaded', 'detail': 'windows'}])
        self.assertNotIn(FAKE['psk'], json.dumps(self.recorded))

    def test_missing_credentials_and_bad_requests_redirect_with_a_message(self):
        self.assertIn('firmware_error=missing', self.download(os='linux', password=self.password).headers['Location'])
        self.assertIn('firmware_error=os', self.download(os='beos', password=self.password).headers['Location'])
        response = self.client.post('/manage/firmware/source', data={'os': 'linux', 'password': self.password},
                                    headers=self.auth)
        self.assertIn(response.status_code, (400, 403))


if __name__ == '__main__':
    unittest.main()
