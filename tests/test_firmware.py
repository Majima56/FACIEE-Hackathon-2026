"""Host simulation only: no AVR toolchain, flashing, wiring or physical outputs."""
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from core.paths import ARDUINO_SOURCE

ROOT = Path(__file__).resolve().parents[1]


@unittest.skipUnless(shutil.which('g++'), 'Requires host g++')
class FirmwareTests(unittest.TestCase):
    def test_transport_recovers_from_a_timeout_mid_send(self):
        transport = ROOT / 'iot-protocol-pi' / 'tests'
        with tempfile.TemporaryDirectory() as directory:
            binary = Path(directory) / 'transport'
            subprocess.run(['g++', '-std=c++11', '-Wall', '-Wextra', '-Werror',
                            '-I', str(transport), '-I', str(ROOT / 'SmartHome' / 'IoTNode'),
                            str(transport / 'sim.cpp'), '-o', str(binary)],
                           check=True, capture_output=True, text=True)
            subprocess.run([str(binary)], check=True, capture_output=True, text=True)

    def test_application_command_safety_and_full_snapshot_json(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)
            (path / 'Secrets.h').write_text('// Empty test fixture; no real credentials.\n')
            binary = path / 'sketch'
            subprocess.run(['g++', '-std=c++11', '-Wall', '-Wextra', '-Werror',
                            f'-DHOME_SENSOR_SKETCH="{ARDUINO_SOURCE / "arduinocode.ino"}"',
                            '-I', str(ROOT / 'tests/firmware'), '-I', str(path),
                            str(ROOT / 'tests/firmware/sketch.cpp'), '-o', str(binary)],
                           check=True, capture_output=True, text=True)
            result = subprocess.run([str(binary)], check=True, capture_output=True, text=True)
        payloads = [json.loads(line) for line in result.stdout.splitlines()]
        self.assertTrue(all(len(json.dumps(p, separators=(',', ':'))) <= 384 for p in payloads))
        sample = next(p for p in payloads if p['type'] == 'telemetry')
        self.assertEqual(sample['dht'], {'temp': 23.5, 'hum': 45, 'sample_ts': 2000})
        self.assertEqual(sample['gas']['raw'], 187)
        self.assertEqual(sample['gas']['sample_ts'], 2000)
        self.assertEqual(sample['pir']['motion'], 1)
        self.assertEqual(sample['relay']['on'], 0)
        kinds = {p['type'] for p in payloads}
        self.assertTrue({'boot', 'telemetry', 'relay', 'ack', 'info', 'rfid'} <= kinds)
        self.assertTrue(any(p.get('id') == '3' * 32 and p['type'] == 'telemetry' for p in payloads))
        self.assertTrue(any(p.get('dht', {}).get('error') == 1 for p in payloads))
        rfid = next(p for p in payloads if p['type'] == 'rfid')
        self.assertEqual(rfid['enrollment_id'], '8' * 32)
        self.assertTrue(any(p.get('rfid_enrollment') == 1 for p in payloads if p['type'] == 'info'))
        info = next(p for p in payloads if p['type'] == 'info')
        self.assertEqual(info['outputs'], '4,22,23,24,25,26,27,28,29')
        outputs = [p for p in payloads if p['type'] == 'output']
        self.assertEqual(outputs[0], {'ts': outputs[0]['ts'], 'type': 'output', 'id': 'c' + '1' * 31,
                                      'pin': 22, 'on': 1, 'pulse': 0})
        self.assertTrue(any(p.get('pulse') == 1 and p['pin'] == 23 for p in outputs))
        refused = next(p for p in payloads if p.get('id') == 'c' + '2' * 31)
        self.assertEqual((refused['type'], refused['msg']), ('error', 'output pin not allowed'))
        direct_gas = next(p for p in payloads if p['type'] == 'gas')
        self.assertEqual(direct_gas['sample_ts'], 2000)


if __name__ == '__main__':
    unittest.main()
