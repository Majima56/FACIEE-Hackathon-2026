"""Package canonical Arduino sources for explicit operator-controlled installation.

`source_package()` is the plain Arduino IDE source archive. `firmware_bundle()` adds a
standalone compile/upload tool for one operating system (SmartHome/installer/), and
optionally a Secrets.h generated from the private firmware credential file that only
`SmartHome/installer/store_credentials.py` (run with sudo on the Pi) creates.
"""
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import re
import stat
from zipfile import ZipFile, ZipInfo, ZIP_DEFLATED
from core.paths import PROJECT_ROOT, ARDUINO_SOURCE, ARDUINO_TRANSPORT, ARDUINO_INSTALLER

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


# Standalone tool: pinned to the versions the AVR build was checked with (2026-12-11).
CLI_VERSION = '1.6.0'
AVR_CORE = '1.8.8'
LIBRARIES = (('DHT sensor library', '1.4.7'), ('Adafruit Unified Sensor', '1.1.15'), ('MFRC522', '1.4.12'))
# SHA-256 from the official release file 1.6.0-checksums.txt (github.com/arduino/arduino-cli).
CLI_CHECKSUMS = {
    'arduino-cli_1.6.0_Linux_64bit.tar.gz': '321ee249f44c78053234fec0f36101092bc6021bf24939e15e0cc2449c5ed250',
    'arduino-cli_1.6.0_Linux_32bit.tar.gz': 'eacd2d420f902cc5d0d779d033b38fd654de099d9b23c09246958a6ba40ef016',
    'arduino-cli_1.6.0_Linux_ARM64.tar.gz': '2ed4e1436bb3be1265966af8eba95dd25e28f3a9f92d0a58d371ed14dbaf550f',
    'arduino-cli_1.6.0_Linux_ARMv7.tar.gz': '4936285be94c9327d8bc44124123789ed9bf6c0288bf826a4c2dd1ba98548667',
    'arduino-cli_1.6.0_Linux_ARMv6.tar.gz': 'f85f37f0a50f1742ce18851469d8c66ecb1b624e809525722e96ba4eb82ba183',
    'arduino-cli_1.6.0_macOS_64bit.tar.gz': 'af6a30cf5f57cc076b45fe55c6fd389440156f70706e7f8d3302a11a9fe32913',
    'arduino-cli_1.6.0_macOS_ARM64.tar.gz': 'dc70f037fcbc8e7add892282bed5bab5eac317ff00bf0dd2f21e4a8e1d338a1c',
    'arduino-cli_1.6.0_Windows_64bit.zip': '2769b9b282ce597db9679d8ec14d726d57004ca4205ef4d7a795bf36b6cdc9d8',
    'arduino-cli_1.6.0_Windows_32bit.zip': 'ce3681599b02a2c917a44a9a7caf2e4e87919ba38438b3c46ee1499f6771468a',
    'arduino-cli_1.6.0_Windows_ARM64.zip': 'ac31be09fcb5ca34af5450ba5a3106ea23394561d6a187cb9f4074756d18b0c6',
}
TARGETS = {'windows': 'Windows 10/11', 'linux': 'Linux', 'macos': 'macOS'}
LANGUAGES = ('ro', 'en')
# Messages are pasted into quoted shell and PowerShell strings: no quotes, $, backtick or backslash.
SAFE_MESSAGE = re.compile(r"[A-Za-z0-9 .,:;!?()/_+=%*-]*")
CREDENTIALS_NAME = 'firmware-credentials.json'
EXECUTABLE = 0o755


def validate_credentials(value):
    """Device provisioning for Secrets.h; raises ValueError without echoing any value."""
    if not isinstance(value, dict):
        raise ValueError('Invalid firmware credential file')
    ssid, wifi = value.get('ssid'), value.get('wifi_password')
    identity, psk = value.get('identity'), value.get('psk')

    def printable(text, low, high):
        return isinstance(text, str) and low <= len(text) <= high and all(32 <= ord(c) <= 126 for c in text)
    if not printable(ssid, 1, 32):
        raise ValueError('The IoT network name must be 1–32 printable ASCII characters')
    if not printable(wifi, 8, 63):
        raise ValueError('The IoT Wi-Fi password must be 8–63 printable ASCII characters')
    if not isinstance(identity, str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,48}', identity):
        raise ValueError('Invalid device identity')
    if not isinstance(psk, str) or not re.fullmatch(r'[0-9a-f]{32}', psk):
        raise ValueError('The device key must be 32 lowercase hexadecimal characters')
    return {'ssid': ssid, 'wifi_password': wifi, 'identity': identity, 'psk': psk}


def load_credentials(path):
    """Read the private credential file (owned by this account, mode 0600)."""
    path = Path(path)
    info = path.lstat()
    if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or stat.S_IMODE(info.st_mode) & 0o077:
        raise ValueError('The firmware credential file must be owned by this account and private (0600)')
    try:
        value = json.loads(path.read_text(encoding='ascii'))
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise ValueError('Invalid firmware credential file') from None
    return validate_credentials(value)


def secrets_header(credentials):
    value = validate_credentials(credentials)
    # json.dumps of printable ASCII is a valid C string literal (only \" and \\ escapes).
    lines = ['// Generated by Hearth-Berry for one device. Private: do not share, commit or upload.',
             '#pragma once',
             f'#define IOT_SSID {json.dumps(value["ssid"])}',
             f'#define IOT_WIFI_PASSWORD {json.dumps(value["wifi_password"])}',
             f'#define IOT_IDENTITY {json.dumps(value["identity"])}',
             f'#define IOT_PSK {json.dumps(value["psk"])}']
    return ('\n'.join(lines) + '\n').encode('ascii')


def _messages(language, root):
    catalog = json.loads((root / 'messages.json').read_text(encoding='utf-8'))
    messages = catalog[language]
    if set(messages) != set(catalog['en']) or not all(SAFE_MESSAGE.fullmatch(m) for m in messages.values()):
        raise ValueError('Installer messages are incomplete or contain unsafe characters')
    return messages


def _fill(text, values):
    for key, value in values.items():
        text = text.replace(f'@@{key}@@', value)
    leftover = re.search(r'@@[A-Z_]+@@', text)
    if leftover:
        raise ValueError(f'Unfilled installer placeholder {leftover.group(0)}')
    return text


def _readme(template, target, credentials, values):
    keep = {target, 'credentials' if credentials else 'nocredentials'}
    lines = []
    for line in template.splitlines():
        match = re.match(r'\{(windows|linux|macos|credentials|nocredentials)\}', line)
        if match:
            if match.group(1) not in keep:
                continue
            line = line[match.end():]
        lines.append(line)
    return _fill('\n'.join(lines) + '\n', values).replace('{os_name}', TARGETS[target])


def firmware_bundle(target, *, credentials=None, language='ro', root=ROOT, installer=ARDUINO_INSTALLER):
    """ZIP for one operating system: sources, standalone tool, instructions and manifest."""
    if target not in TARGETS:
        raise ValueError('Unknown operating system')
    language = language if language in LANGUAGES else 'en'
    sources = {}
    for name, relative in SOURCES.items():
        data = (root / relative).read_bytes()
        if len(data) > 65536:
            raise ValueError('Firmware source exceeds its packaging limit')
        sources[name] = data
    if credentials is not None:
        sources['SmartHome/Secrets.h'] = secrets_header(credentials)
    values = dict(_messages(language, installer), CLI_VERSION=CLI_VERSION, AVR_CORE=AVR_CORE,
                  LIBRARY_LIST=', '.join(f'{name} {version}' for name, version in LIBRARIES))
    if target == 'windows':
        values['PS_LIBRARIES'] = ', '.join(f"'{name}@{version}'" for name, version in LIBRARIES)
        values['PS_CHECKSUMS'] = '\n'.join(f"    '{asset}' = '{digest}'" for asset, digest in CLI_CHECKSUMS.items()
                                           if '_Windows_' in asset)
        tool = {'tools/install.ps1': (_fill((installer / 'install.ps1').read_text(encoding='utf-8'), values), False),
                'Install-Arduino.bat': ((installer / 'Install-Arduino.bat').read_text(encoding='ascii'), False)}
    else:
        values['SHELL_LIBRARIES'] = ' '.join(f'"{name}@{version}"' for name, version in LIBRARIES)
        values['SHELL_CHECKSUMS'] = '\n'.join(f'  {asset}) EXPECTED={digest} ;;' for asset, digest in CLI_CHECKSUMS.items()
                                              if '_Windows_' not in asset)
        launcher = 'Install-Arduino.command' if target == 'macos' else 'Install-Arduino.sh'
        tool = {'tools/install.sh': (_fill((installer / 'install.sh').read_text(encoding='utf-8'), values), True),
                launcher: ((installer / 'Install-Arduino.command').read_text(encoding='ascii'), True)}
    readmes = {'CITESTE-MA.txt': 'README.ro.txt', 'README.txt': 'README.en.txt'}
    texts = {name: _readme((installer / source).read_text(encoding='utf-8'), target, credentials is not None, values)
             for name, source in readmes.items()}
    newline = '\r\n' if target == 'windows' else '\n'
    manifest = {'format': 2, 'target': 'Arduino Mega 2560', 'operating_system': target,
                'contains_credentials': credentials is not None,
                'tools': {'arduino-cli': CLI_VERSION, 'arduino:avr': AVR_CORE, 'libraries': dict(LIBRARIES)},
                'sources': {name: sha256(data).hexdigest() for name, data in sources.items()
                            if name != 'SmartHome/Secrets.h'}}
    folder = f'hearth-berry-arduino-{target}/'
    buffer = BytesIO()
    with ZipFile(buffer, 'w', compression=ZIP_DEFLATED) as archive:
        def add(name, data, executable=False):
            info = ZipInfo(folder + name, date_time=(2026, 12, 11, 0, 0, 0))
            info.create_system = 3      # Unix, so unzip/Archive Utility keep the permissions
            mode = 0o600 if name == 'SmartHome/Secrets.h' else EXECUTABLE if executable else 0o644
            info.external_attr = (stat.S_IFREG | mode) << 16
            info.compress_type = ZIP_DEFLATED
            archive.writestr(info, data)
        for name, data in sources.items():
            add(name, data)
        for name, (text, executable) in tool.items():
            if name.endswith(('.bat', '.ps1')):
                text = text.replace('\r\n', '\n').replace('\n', '\r\n')
            add(name, text.encode('ascii'), executable)
        for name, text in texts.items():
            add(name, text.replace('\n', newline).encode('utf-8'))
        add('manifest.json', (json.dumps(manifest, indent=2) + '\n').encode('ascii'))
    buffer.seek(0)
    return buffer
