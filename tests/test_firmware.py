"""Host simulation only: no AVR toolchain, flashing, wiring or physical outputs."""
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]


@unittest.skipUnless(shutil.which('g++'), 'Requires host g++')
class FirmwareTests(unittest.TestCase):
    def test_application_command_safety_and_full_snapshot_json(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)
            (path / 'Secrets.h').write_text('// Empty test fixture; no real credentials.\n')
            binary = path / 'sketch'
            subprocess.run(['g++', '-std=c++11', '-Wall', '-Wextra', '-Werror',
                            '-I', str(ROOT / 'tests/firmware'), '-I', str(path),
                            str(ROOT / 'tests/firmware/sketch.cpp'), '-o', str(binary)],
                           check=True, capture_output=True, text=True)
            result = subprocess.run([str(binary)], check=True, capture_output=True, text=True)
        payloads = [json.loads(line) for line in result.stdout.splitlines()]
        self.assertTrue(all(len(json.dumps(p, separators=(',', ':'))) <= 384 for p in payloads))
        sample = next(p for p in payloads if p['type'] == 'telemetry')
        self.assertEqual(sample['dht'], {'temp': 23.5, 'hum': 45})
        self.assertEqual(sample['gas']['raw'], 187)
        self.assertEqual(sample['pir']['motion'], 1)
        self.assertEqual(sample['relay']['on'], 0)
        kinds = {p['type'] for p in payloads}
        self.assertTrue({'boot', 'telemetry', 'relay', 'ack', 'info', 'rfid'} <= kinds)
        self.assertTrue(any(p.get('id') == '3' * 32 and p['type'] == 'telemetry' for p in payloads))
        self.assertTrue(any(p.get('dht') == {'error': 1} for p in payloads))


if __name__ == '__main__':
    unittest.main()
