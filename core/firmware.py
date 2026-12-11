"""Package canonical Arduino sources for explicit operator-controlled installation."""
from hashlib import sha256
from io import BytesIO
import json
from zipfile import ZipFile, ZIP_DEFLATED
from core.paths import PROJECT_ROOT, ARDUINO_SOURCE, ARDUINO_TRANSPORT

ROOT = PROJECT_ROOT
# An allowlist, not a directory traversal. Never include a provisioning header.
SOURCES = {'SmartHome/SmartHome.ino': str((ARDUINO_SOURCE / 'arduinocode.ino').relative_to(ROOT)),
           'SmartHome/Command.h': str((ARDUINO_SOURCE / 'Command.h').relative_to(ROOT)),
           'SmartHome/IoTLink.h': str((ARDUINO_TRANSPORT / 'IoTLink.h').relative_to(ROOT))}
INSTRUCTIONS = '''Hearth-Berry Arduino sensor program

1. Extract this archive and open SmartHome/SmartHome.ino in Arduino IDE.
2. Add your existing local Secrets.h from the already paired Arduino project.
   This package deliberately contains no credentials and never generates keys.
3. Use your existing Arduino Mega 2560 board/core and installed DHT sensor
   library, Adafruit Unified Sensor and MFRC522 libraries.
4. Check the actual wiring and compile. Review SRAM/flash use and any errors.
   Current source preserves PIR D2; an older handoff claimed D24. Verify wiring.
5. Upload explicitly using your established local method and a safe test setup.
   Uploading resets the board and commands its relay output off at startup.
6. Return to Hearth-Berry System, wait for real telemetry, then check Device.

This is source, not a compiled image or a verified hardware deployment.
It neither changes the Pi service nor adds an over-the-air update mechanism.
IoTLink owns Serial1; USB is diagnostics/programming, not the new telemetry API.
manifest.json records the source hashes for this package, not a digital signature.
Keep the working project/provisioning header available as your recovery route.
'''


def source_package(root=ROOT):
    content = {}
    for target, relative in SOURCES.items():
        data = (root / relative).read_bytes()
        if len(data) > 65536:
            raise ValueError('Firmware source exceeds its packaging limit')
        content[target] = data
    manifest = {'format': 1, 'target': 'Arduino Mega 2560', 'contains_credentials': False,
                'sources': {name: sha256(data).hexdigest() for name, data in content.items()}}
    buffer = BytesIO()
    with ZipFile(buffer, 'w', compression=ZIP_DEFLATED) as archive:
        for name, data in content.items():
            archive.writestr(name, data)
        archive.writestr('SmartHome/README.txt', INSTRUCTIONS)
        archive.writestr('SmartHome/manifest.json', json.dumps(manifest, indent=2) + '\n')
    buffer.seek(0)
    return buffer
