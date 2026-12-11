"""Canonical source locations; operational secrets are never resolved here."""
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
ARDUINO_SOURCE = PROJECT_ROOT / 'SmartHome' / 'Arduino to Rasp'
ARDUINO_TRANSPORT = PROJECT_ROOT / 'SmartHome' / 'IoTNode'
IOT_CLIENT_SOURCE = PROJECT_ROOT / 'iot-protocol-pi' / 'iot-service' / 'iot_client.py'
ARDUINO_INSTALLER = PROJECT_ROOT / 'SmartHome' / 'installer'
