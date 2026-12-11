#!/usr/bin/env python3
"""Copy ONE device's Arduino provisioning into a private file of the Hearth-Berry app.

Why: the System page can then offer firmware bundles that already contain Secrets.h
(decision D52). The web backend still never reads the broker's PSK database; this
script, run once by an administrator with sudo, copies only the chosen identity.

Run on the Pi from the application folder (system Python 3, standard library only;
self-contained on purpose so that root does not import application code):

    sudo python3 SmartHome/installer/store_credentials.py \
        --management-config /home/dietpi/<private-dir>/management.json

Inputs:
  --management-config  the app's private management JSON; the credential file is
                       written next to it as firmware-credentials.json, owned by the
                       same account, mode 0600 (the directory must be private, 0700).
  --identity           device identity in the broker PSK file (default esp8266-01).
  --psk-file           broker PSK file, lines "identity:hex" (default /etc/mosquitto/iot/psk).
  --hostapd-config     optional hostapd.conf to read ssid= and wpa_passphrase= from;
                       otherwise the Wi-Fi password is asked (hidden) and --ssid is used.
  --ssid               IoT network name when hostapd is not read (default Hackathon-IoT).
  --remove             delete the stored file instead (bundles with credentials stop).
Output: one line naming the file; never prints a secret. Exit status 1 on any error.
Side effects: creates/replaces or deletes that one file. Nothing else is changed.
"""
import argparse
import getpass
import json
import os
from pathlib import Path
import re
import stat
import sys

NAME = 'firmware-credentials.json'


def fail(message):
    sys.exit(f'Error: {message}')


def printable(text, low, high):
    return isinstance(text, str) and low <= len(text) <= high and all(32 <= ord(c) <= 126 for c in text)


def device_psk(path, identity):
    matches = []
    for line in Path(path).read_text(encoding='ascii').splitlines():
        name, sep, value = line.strip().partition(':')
        if sep and name == identity:
            matches.append(value.strip())
    if len(matches) != 1:
        fail(f'expected exactly one entry for {identity!r} in {path}')
    try:
        psk = bytes.fromhex(matches[0]).decode('ascii')
    except (ValueError, UnicodeDecodeError):
        fail(f'the entry for {identity!r} is not a hex-encoded ASCII key')
    if not re.fullmatch(r'[0-9a-f]{32}', psk):
        fail('the device key is not 32 lowercase hexadecimal characters (unexpected format)')
    return psk


def hostapd_values(path):
    values = {}
    for line in Path(path).read_text(encoding='utf-8').splitlines():
        key, sep, value = line.partition('=')
        if sep and key.strip() in ('ssid', 'wpa_passphrase'):
            values[key.strip()] = value.rstrip('\n')
    if 'ssid' not in values or 'wpa_passphrase' not in values:
        fail(f'{path} has no ssid= and wpa_passphrase= lines')
    return values['ssid'], values['wpa_passphrase']


def target_path(config):
    config = Path(config).resolve()
    if not config.is_file():
        fail(f'management configuration not found: {config}')
    directory = config.parent
    info = directory.stat()
    if stat.S_IMODE(info.st_mode) & 0o077:
        fail(f'{directory} must be private (chmod 700) before secrets are stored there')
    owner = config.stat()
    return directory / NAME, owner.st_uid, owner.st_gid


def main():
    parser = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    parser.add_argument('--management-config', required=True)
    parser.add_argument('--identity', default='esp8266-01')
    parser.add_argument('--psk-file', default='/etc/mosquitto/iot/psk')
    parser.add_argument('--hostapd-config')
    parser.add_argument('--ssid', default='Hackathon-IoT')
    parser.add_argument('--remove', action='store_true')
    args = parser.parse_args()
    path, uid, gid = target_path(args.management_config)
    if args.remove:
        try:
            path.unlink()
        except FileNotFoundError:
            pass
        print(f'Removed {path} (if it existed). Bundles with credentials are no longer offered.')
        return
    if os.geteuid() != 0:
        fail('run with sudo: the broker key file is readable only by root')
    if not re.fullmatch(r'[A-Za-z0-9_-]{1,48}', args.identity):
        fail('invalid identity')
    psk = device_psk(args.psk_file, args.identity)
    if args.hostapd_config:
        ssid, wifi = hostapd_values(args.hostapd_config)
    else:
        ssid = args.ssid
        wifi = getpass.getpass('IoT Wi-Fi password (hidden): ')
        if getpass.getpass('Repeat the IoT Wi-Fi password: ') != wifi:
            fail('the two passwords differ')
    if not printable(ssid, 1, 32):
        fail('the network name must be 1-32 printable ASCII characters')
    if not printable(wifi, 8, 63):
        fail('the Wi-Fi password must be 8-63 printable ASCII characters')
    data = json.dumps({'ssid': ssid, 'wifi_password': wifi, 'identity': args.identity, 'psk': psk}) + '\n'
    temporary = path.with_name(f'.{NAME}.{os.getpid()}')
    fd = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        with os.fdopen(fd, 'w', encoding='ascii') as handle:
            os.fchown(handle.fileno(), uid, gid)
            os.fchmod(handle.fileno(), 0o600)
            handle.write(data)
        os.replace(temporary, path)
    except BaseException:
        temporary.unlink(missing_ok=True)
        raise
    print(f'Stored the provisioning of {args.identity!r} in {path} (owner uid {uid}, mode 0600). '
          'Restart is not needed; the System page offers bundles with credentials.')


if __name__ == '__main__':
    main()
