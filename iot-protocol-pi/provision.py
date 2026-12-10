#!/usr/bin/env python3
"""Create local Secrets.h. Input is visible to support pasting; no output contains secrets."""
import json, os, re
from pathlib import Path
wifi = input('IoT Wi-Fi password (visible): ')
psk = input('ESP8266 PSK (visible): ').strip()
if not 8 <= len(wifi) <= 63 or not wifi.isascii() or any(ord(c)<32 or ord(c)>126 for c in wifi):
    raise SystemExit('Expected printable ASCII WPA2 passphrase, 8–63 chars')
if not re.fullmatch(r'[0-9a-f]{32}',psk):
    raise SystemExit('Expected 32 lowercase hexadecimal ASCII characters')
p = Path(__file__).resolve().parent/'arduino/IoTNode/Secrets.h'
fd=os.open(p,os.O_WRONLY|os.O_CREAT|os.O_TRUNC,0o600)
with os.fdopen(fd,'w') as f:
    f.write('#pragma once\n#define IOT_SSID "Hackathon-IoT"\n#define IOT_IDENTITY "esp8266-01"\n')
    f.write('#define IOT_WIFI_PASSWORD '+json.dumps(wifi)+'\n#define IOT_PSK '+json.dumps(psk)+'\n')
os.chmod(p,0o600)
print('Created local Secrets.h; do not commit it.')
