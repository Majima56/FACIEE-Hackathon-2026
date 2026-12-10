"""Interfata Arduino Mega - Raspberry Pi cu securitate PIR + RFID. Necesita pyserial."""
import argparse
import json
import logging
import time
from dataclasses import dataclass
from enum import Enum
from typing import Optional, Set

import serial

AUTHORIZED_UIDS: Set[str] = {"231BB5FA"}  # Editeaza aici UID-urile autorizate (MAJUSCULE)


class SecurityState(str, Enum):
    DISARMED = "DISARMED"
    ARMING = "ARMING"       # cronometru 30s inainte de armare efectiva
    ARMED = "ARMED"
    ALARM = "ALARM"


@dataclass
class SecurityConfig:
    authorized_uids: Set[str]
    arm_delay_sec: float = 30.0
    rfid_cooldown_sec: float = 1.5


def notify_intrusion(message: str, event_data: dict):
    """Notifica la declansarea alarmei PIR. Inlocuieste aici cu Telegram / email / webhook."""
    logging.critical("[NOTIFY] %s | data=%s", message, event_data)


class PirRfidSecurityController:
    def __init__(self, config: SecurityConfig):
        self.config = config
        self.state = SecurityState.DISARMED
        self._arm_deadline: Optional[float] = None
        self._alarm_sent: bool = False
        self._last_uid: Optional[str] = None
        self._last_uid_time: float = 0.0

    def _set_state(self, new_state: SecurityState, reason: str = ""):
        if new_state != self.state:
            old = self.state.value
            self.state = new_state
            msg = f"[SECURITY] {old} -> {new_state.value}"
            if reason:
                msg += f" ({reason})"
            logging.info(msg)

    def _start_arming(self, uid: str):
        self._alarm_sent = False
        self._arm_deadline = time.monotonic() + self.config.arm_delay_sec
        self._set_state(
            SecurityState.ARMING,
            f"card {uid}; armare in {self.config.arm_delay_sec:.0f}s",
        )

    def _disarm(self, uid: str):
        self._arm_deadline = None
        self._alarm_sent = False
        self._set_state(SecurityState.DISARMED, f"card {uid}")

    def on_boot(self):
        # Arduino porneste cu releul oprit si trimite starea initiala PIR
        self._arm_deadline = None
        self._alarm_sent = False
        self._set_state(SecurityState.DISARMED, "boot Arduino")

    def on_motion(self, motion: bool, event_data: dict):
        if not motion:
            return

        if self.state in (SecurityState.DISARMED, SecurityState.ARMING):
            # In DISARMED sau in cele 30s de ARMING nu facem nimic pentru alarma
            logging.debug("[SECURITY] Miscare ignorata in starea %s.", self.state.value)
        elif self.state == SecurityState.ARMED:
            self._set_state(SecurityState.ALARM, "miscare PIR detectata")
            if not self._alarm_sent:
                self._alarm_sent = True
                notify_intrusion("Alerta securitate: miscare PIR detectata!", event_data)
        elif self.state == SecurityState.ALARM:
            logging.warning("[SECURITY] Miscare suplimentara in starea ALARM.")

    def on_rfid(self, uid: str):
        normalized_uid = uid.strip().upper()
        now = time.monotonic()

        if normalized_uid == self._last_uid and (now - self._last_uid_time) < self.config.rfid_cooldown_sec:
            return
        self._last_uid = normalized_uid
        self._last_uid_time = now

        if normalized_uid not in self.config.authorized_uids:
            logging.warning("[SECURITY] Card RFID neautorizat: %s (stare: %s)", normalized_uid, self.state.value)
            return

        if self.state == SecurityState.DISARMED:
            self._start_arming(normalized_uid)
        elif self.state in (SecurityState.ARMING, SecurityState.ARMED, SecurityState.ALARM):
            self._disarm(normalized_uid)

    def tick(self):
        """Verifica expirarea cronometrului de 30s pentru armare."""
        if self.state == SecurityState.ARMING and self._arm_deadline is not None:
            if time.monotonic() >= self._arm_deadline:
                self._arm_deadline = None
                self._set_state(SecurityState.ARMED, "cronometru 30s finalizat")


@dataclass
class SensorData:
    temperature: Optional[float] = None
    humidity: Optional[float] = None
    gas_raw: Optional[int] = None
    motion: Optional[bool] = None
    rfid_uid: Optional[str] = None
    relay_on: Optional[bool] = None
    arduino_ts: Optional[int] = None
    received_at: Optional[float] = None
    dht_error: bool = False


class ArduinoSensors:
    def __init__(self, port="/dev/ttyACM0", baudrate=115200):
        self.connection = serial.Serial(port, baudrate, timeout=0.2, write_timeout=1)
        self.data = SensorData()
        self._buffer = bytearray()
        self._discard = False

    def read_event(self):
        """Citeste un eveniment; None la timeout sau mesaj invalid."""
        chunk = self.connection.read_until(b"\n", size=1024)
        if not chunk:
            return None
        if self._discard:
            self._discard = not chunk.endswith(b"\n")
            return None
        self._buffer.extend(chunk)
        if len(self._buffer) > 1024:
            self._buffer.clear()
            self._discard = not chunk.endswith(b"\n")
            return None
        if not chunk.endswith(b"\n"):
            return None
        line = bytes(self._buffer)
        self._buffer.clear()
        try:
            event = json.loads(line.decode("utf-8"))
            if not isinstance(event, dict) or not isinstance(event.get("type"), str):
                raise ValueError("Format eveniment invalid")
            self._update(event)
        except (ValueError, KeyError, TypeError) as exc:
            logging.warning("Mesaj invalid: %s", exc)
            return None
        return event

    def _update(self, event):
        kind = event["type"]
        if kind == "boot":
            self.data = SensorData()
        d = self.data
        if kind == "dht":
            if event.get("error"):
                d.temperature = d.humidity = None
                d.dht_error = True
            else:
                temp, hum = float(event["temp"]), float(event["hum"])
                d.temperature, d.humidity = temp, hum
                d.dht_error = False
        elif kind == "gas":
            d.gas_raw = int(event["raw"])
        elif kind == "pir":
            d.motion = bool(event["motion"])
        elif kind == "rfid":
            d.rfid_uid = str(event["uid"]).strip().upper()
        elif kind == "relay":
            d.relay_on = bool(event["on"])
        d.arduino_ts = event.get("ts")
        d.received_at = time.time()

    def set_relay(self, on: bool):
        """Trimite comanda; starea se actualizeaza la raspunsul Arduino."""
        self.connection.write(b"RELAY 1\n" if on else b"RELAY 0\n")

    def ping(self):
        self.connection.write(b"PING\n")

    def close(self):
        self.connection.close()

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()


def process_event(event, sensors: ArduinoSensors, security: PirRfidSecurityController):
    data = sensors.data
    kind = event["type"]

    if kind == "boot":
        logging.info("Arduino a pornit (ts=%s)", event.get("ts"))
        security.on_boot()
    elif kind == "dht":
        if data.dht_error:
            logging.debug("DHT11: eroare de citire")
        else:
            logging.debug("Temp: %.1f C | Hum: %.0f%%", data.temperature, data.humidity)
    elif kind == "gas":
        logging.debug("Gaz (ADC): %d", data.gas_raw)
    elif kind == "pir":
        logging.info("PIR miscare: %s", data.motion)
        security.on_motion(bool(data.motion), event)
    elif kind == "rfid":
        logging.info("Card RFID scanat: %s", data.rfid_uid)
        if data.rfid_uid:
            security.on_rfid(data.rfid_uid)
    elif kind == "relay":
        logging.info("Stare releu confirmata de Arduino: %s", data.relay_on)
    else:
        logging.info("Eveniment: %s", event)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", default="/dev/ttyACM0")
    args = parser.parse_args()

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(message)s",
    )

    config = SecurityConfig(authorized_uids={u.strip().upper() for u in AUTHORIZED_UIDS})

    try:
        with ArduinoSensors(args.port) as sensors:
            security = PirRfidSecurityController(config)
            logging.info("Conectat la %s. UID-uri autorizate: %s", args.port, sorted(config.authorized_uids))
            while True:
                event = sensors.read_event()
                if event is not None:
                    process_event(event, sensors, security)
                security.tick()
    except KeyboardInterrupt:
        print("\nCitire oprita.")
    except serial.SerialException as exc:
        logging.error("Conexiune seriala: %s", exc)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())