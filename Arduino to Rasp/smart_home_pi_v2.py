"""Interfata Arduino Mega - Raspberry Pi. Necesita pyserial."""
import argparse
import json
import logging
import time
from dataclasses import dataclass
from typing import Optional

import serial


@dataclass
class SensorData:
    temperature: Optional[float] = None  # grade Celsius
    humidity: Optional[float] = None     # procente
    gas_raw: Optional[int] = None        # ADC: 0-1023
    motion: Optional[bool] = None
    rfid_uid: Optional[str] = None       # ultimul card scanat
    relay_on: Optional[bool] = None
    arduino_ts: Optional[int] = None     # millis(), nu ora reala
    received_at: Optional[float] = None # timp Unix pe Raspberry Pi
    dht_error: bool = False


class ArduinoSensors:
    def __init__(self, port='/dev/ttyACM0', baudrate=115200):
        self.connection = serial.Serial(port, baudrate, timeout=1, write_timeout=1)
        self.data = SensorData()
        self._buffer = bytearray()
        self._discard = False

    def read_event(self):
        """Citeste un eveniment; None la timeout sau mesaj invalid."""
        chunk = self.connection.read_until(b'\n', size=1024)
        if not chunk:
            return None
        if self._discard:
            self._discard = not chunk.endswith(b'\n')
            return None
        self._buffer.extend(chunk)
        if len(self._buffer) > 1024:
            self._buffer.clear()
            self._discard = not chunk.endswith(b'\n')
            return None
        if not chunk.endswith(b'\n'):
            return None
        line = bytes(self._buffer)
        self._buffer.clear()
        try:
            event = json.loads(line.decode('utf-8'))
            if not isinstance(event, dict) or not isinstance(event.get('type'), str):
                raise ValueError('Format eveniment invalid')
            self._update(event)
        except (ValueError, KeyError, TypeError) as exc:
            logging.warning('Mesaj invalid: %s', exc)
            return None
        return event

    def _update(self, event):
        kind = event['type']
        if kind == 'boot':
            self.data = SensorData()
        d = self.data
        if kind == 'dht':
            if event.get('error'):
                d.temperature = d.humidity = None
                d.dht_error = True
            else:
                temp, hum = float(event['temp']), float(event['hum'])
                d.temperature, d.humidity = temp, hum
                d.dht_error = False
        elif kind == 'gas':
            d.gas_raw = int(event['raw'])
        elif kind == 'pir':
            d.motion = bool(event['motion'])
        elif kind == 'rfid':
            d.rfid_uid = str(event['uid'])
        elif kind == 'relay':
            d.relay_on = bool(event['on'])
        d.arduino_ts = event.get('ts')
        d.received_at = time.time()

    def set_relay(self, on: bool):
        """Trimite comanda; starea se actualizeaza la raspunsul Arduino."""
        self.connection.write(b'RELAY 1\n' if on else b'RELAY 0\n')

    def ping(self):
        self.connection.write(b'PING\n')

    def close(self):
        self.connection.close()

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()


def process_event(event, sensors):
    """Adauga aici algoritmii tai. Apelata pentru fiecare eveniment valid."""
    data = sensors.data
    kind = event['type']
    if kind == 'dht':
        if data.dht_error:
            print('DHT11: eroare de citire')
        else:
            print(f'Temperatura: {data.temperature:.1f} C | Umiditate: {data.humidity:.0f}%')
    elif kind == 'gas':
        print(f'Gaz (ADC): {data.gas_raw}')
    elif kind == 'pir':
        print(f'Miscare: {data.motion}')
    elif kind == 'rfid':
        print(f'Card RFID: {data.rfid_uid}')
    elif kind == 'relay':
        print(f'Releu: {data.relay_on}')
    else:
        print(event)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--port', default='/dev/ttyACM0')
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO)
    try:
        with ArduinoSensors(args.port) as sensors:
            print(f'Conectat la {args.port}. Astept date...')
            while True:
                event = sensors.read_event()
                if event is not None:
                    process_event(event, sensors)
    except KeyboardInterrupt:
        print('\nCitire oprita.')
    except serial.SerialException as exc:
        logging.error('Conexiune seriala: %s', exc)
        return 1
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
