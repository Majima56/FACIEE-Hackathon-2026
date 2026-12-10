"""Interfata unificata Arduino Mega - Raspberry Pi: securitate PIR+RFID, gaz/releu si webhook. Necesita pyserial."""
import argparse
import json
import logging
import select
import sys
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from enum import Enum
from typing import Optional, Set

import serial

# ---------------- CONFIGURARE ----------------
AUTHORIZED_UIDS: Set[str] = {"231BB5FA"}  # UID-uri RFID autorizate (MAJUSCULE)
ARM_DELAY_SEC: float = 30.0
RFID_COOLDOWN_SEC: float = 1.5

GAS_THRESHOLD: int = 400
SAFE_THRESHOLD: int = 300
TRIGGER_CONSECUTIVE_READINGS: int = 3
COOLDOWN_SEC: float = 15.0
REQUIRE_MANUAL_RESET: bool = True
GAS_ALERT_MESSAGE: str = "alimentarea cu gaz/curent a fost oprita, aerisire activata"

WEBHOOK_URL: str = ""  # Ex: "http://192.168.1.50:8123/api/webhook/smart_home"
WEBHOOK_TIMEOUT_SEC: float = 5.0


class SecurityState(str, Enum):
    DISARMED = "DISARMED"
    ARMING = "ARMING"
    ARMED = "ARMED"
    ALARM = "ALARM"


class GasState(str, Enum):
    NORMAL = "NORMAL"
    GAS_ALERT = "GAS_ALERT"
    COOLDOWN = "COOLDOWN"


@dataclass
class SecurityConfig:
    authorized_uids: Set[str] = field(default_factory=lambda: set(AUTHORIZED_UIDS))
    arm_delay_sec: float = ARM_DELAY_SEC
    rfid_cooldown_sec: float = RFID_COOLDOWN_SEC


@dataclass
class GasConfig:
    gas_threshold: int = GAS_THRESHOLD
    safe_threshold: int = SAFE_THRESHOLD
    trigger_readings: int = TRIGGER_CONSECUTIVE_READINGS
    cooldown_sec: float = COOLDOWN_SEC
    require_manual_reset: bool = REQUIRE_MANUAL_RESET


def send_webhook(alert_type: str, message: str, event_data: dict, webhook_url: Optional[str] = None):
    """Trimite o notificare JSON prin HTTP POST catre WEBHOOK_URL."""
    target_url = (WEBHOOK_URL if webhook_url is None else webhook_url).strip()
    if not target_url:
        logging.warning("[WEBHOOK] WEBHOOK_URL nu este setat; notificarea '%s' nu a fost trimisa.", alert_type)
        return

    payload = {
        "event": alert_type,
        "message": message,
        "pi_time": time.time(),
        "sensor_event": event_data,
    }
    body = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        url=target_url,
        data=body,
        headers={"Content-Type": "application/json"},
        method="POST",
    )

    try:
        with urllib.request.urlopen(req, timeout=WEBHOOK_TIMEOUT_SEC) as resp:
            logging.info("[WEBHOOK] '%s' trimis (HTTP %s).", alert_type, resp.status)
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        logging.error("[WEBHOOK] Eroare la trimiterea '%s': %s", alert_type, exc)


def notify_intrusion(message: str, event_data: dict):
    logging.critical("[NOTIFY_PIR] %s | data=%s", message, event_data)
    send_webhook("pir_intrusion_alarm", message, event_data)


def notify_gas_alert(message: str, event_data: dict):
    logging.critical("[NOTIFY_GAS] %s | data=%s", message, event_data)
    send_webhook("gas_alert", message, event_data)


class PirRfidSecurityController:
    def __init__(self, config: Optional[SecurityConfig] = None):
        self.config = config or SecurityConfig()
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
        self._arm_deadline = None
        self._alarm_sent = False
        self._set_state(SecurityState.DISARMED, "boot Arduino")

    def on_motion(self, motion: bool, event_data: dict):
        if not motion:
            return

        if self.state in (SecurityState.DISARMED, SecurityState.ARMING):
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
        if self.state == SecurityState.ARMING and self._arm_deadline is not None:
            if time.monotonic() >= self._arm_deadline:
                self._arm_deadline = None
                self._set_state(SecurityState.ARMED, "cronometru 30s finalizat")


class GasRelayController:
    def __init__(self, sensors: "ArduinoSensors", config: Optional[GasConfig] = None):
        self.sensors = sensors
        self.config = config or GasConfig()
        self.state = GasState.NORMAL
        self._high_count = 0
        self._cooldown_start: Optional[float] = None
        self._alert_sent = False

    def _set_state(self, new_state: GasState, reason: str = ""):
        if new_state != self.state:
            old = self.state.value
            self.state = new_state
            msg = f"[GAS_CTRL] {old} -> {new_state.value}"
            if reason:
                msg += f" ({reason})"
            logging.info(msg)

    def _engage_gas_cutoff(self, raw_value: int, event_data: dict):
        self._cooldown_start = None
        self._set_state(GasState.GAS_ALERT, f"ADC={raw_value} >= {self.config.gas_threshold}")
        if self.sensors.data.relay_on is not True:
            self.sensors.set_relay(True)
        if not self._alert_sent:
            self._alert_sent = True
            notify_gas_alert(GAS_ALERT_MESSAGE, event_data)

    def on_boot(self):
        self._high_count = 0
        self._cooldown_start = None
        self._alert_sent = False
        self._set_state(GasState.NORMAL, "boot Arduino")
        if self.sensors.data.relay_on is not False:
            self.sensors.set_relay(False)

    def on_gas_reading(self, raw_value: int, event_data: dict):
        if self.state == GasState.NORMAL:
            if raw_value >= self.config.gas_threshold:
                self._high_count += 1
                logging.warning(
                    "[GAS] Valoare ridicata: %d (%d/%d)",
                    raw_value,
                    self._high_count,
                    self.config.trigger_readings,
                )
                if self._high_count >= self.config.trigger_readings:
                    self._high_count = 0
                    self._engage_gas_cutoff(raw_value, event_data)
            else:
                self._high_count = 0

        elif self.state == GasState.GAS_ALERT:
            if self.sensors.data.relay_on is not True:
                self.sensors.set_relay(True)
            if not self._alert_sent:
                self._alert_sent = True
                notify_gas_alert(GAS_ALERT_MESSAGE, event_data)

            if not self.config.require_manual_reset and raw_value <= self.config.safe_threshold:
                self._cooldown_start = time.monotonic()
                self._set_state(GasState.COOLDOWN, f"ADC={raw_value} <= {self.config.safe_threshold}")

        elif self.state == GasState.COOLDOWN:
            if raw_value >= self.config.gas_threshold:
                logging.warning("[GAS] Gazul a crescut din nou in timpul cooldown-ului (%d).", raw_value)
                self._engage_gas_cutoff(raw_value, event_data)
            elif raw_value > self.config.safe_threshold:
                self._cooldown_start = time.monotonic()

    def manual_reset(self):
        current_gas = self.sensors.data.gas_raw
        if current_gas is not None and current_gas > self.config.safe_threshold:
            logging.warning(
                "[GAS_CTRL] Resetare refuzata: nivelul de gaz este inca %d (> %d).",
                current_gas,
                self.config.safe_threshold,
            )
            return
        self._high_count = 0
        self._cooldown_start = None
        self._alert_sent = False
        self._set_state(GasState.NORMAL, "resetare manuala")
        self.sensors.set_relay(False)

    def tick(self):
        if self.state == GasState.COOLDOWN and self._cooldown_start is not None:
            if (time.monotonic() - self._cooldown_start) >= self.config.cooldown_sec:
                self._cooldown_start = None
                self._alert_sent = False
                self._set_state(GasState.NORMAL, "cooldown finalizat")
                self.sensors.set_relay(False)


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
        self.connection.write(b"RELAY 1\n" if on else b"RELAY 0\n")

    def ping(self):
        self.connection.write(b"PING\n")

    def close(self):
        self.connection.close()

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()


def poll_stdin_reset(gas_ctrl: GasRelayController):
    try:
        if not sys.stdin or sys.stdin.closed or not sys.stdin.isatty():
            return
        readable, _, _ = select.select([sys.stdin], [], [], 0.0)
        if readable:
            line = sys.stdin.readline()
            if line and line.strip().lower() == "r":
                gas_ctrl.manual_reset()
    except (OSError, ValueError):
        pass


def process_event(
    event: dict,
    sensors: ArduinoSensors,
    security: PirRfidSecurityController,
    gas_ctrl: GasRelayController,
):
    data = sensors.data
    kind = event["type"]

    if kind == "boot":
        logging.info("Arduino a pornit (ts=%s)", event.get("ts"))
        security.on_boot()
        gas_ctrl.on_boot()
    elif kind == "dht":
        if data.dht_error:
            logging.debug("DHT11: eroare de citire")
        else:
            logging.debug("Temp: %.1f C | Hum: %.0f%%", data.temperature, data.humidity)
    elif kind == "gas":
        logging.debug("Gaz (ADC): %d", data.gas_raw)
        if data.gas_raw is not None:
            gas_ctrl.on_gas_reading(data.gas_raw, event)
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
    parser.add_argument("--webhook-url", default=WEBHOOK_URL)
    parser.add_argument("--threshold", type=int, default=GAS_THRESHOLD)
    parser.add_argument("--safe-threshold", type=int, default=SAFE_THRESHOLD)
    parser.add_argument("--auto-reset", action="store_true", help="Permite revenirea automata a alarmei de gaz dupa cooldown")
    args = parser.parse_args()

    global WEBHOOK_URL
    WEBHOOK_URL = args.webhook_url.strip()

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(message)s",
    )

    sec_config = SecurityConfig(authorized_uids={u.strip().upper() for u in AUTHORIZED_UIDS})
    gas_config = GasConfig(
        gas_threshold=args.threshold,
        safe_threshold=args.safe_threshold,
        require_manual_reset=not args.auto_reset,
    )

    try:
        with ArduinoSensors(args.port) as sensors:
            security = PirRfidSecurityController(sec_config)
            gas_ctrl = GasRelayController(sensors, gas_config)
            logging.info(
                "Conectat la %s | UID-uri: %s | Prag gaz: %d | Webhook: %s",
                args.port,
                sorted(sec_config.authorized_uids),
                gas_config.gas_threshold,
                WEBHOOK_URL or "NECONFIGURAT",
            )
            while True:
                event = sensors.read_event()
                if event is not None:
                    process_event(event, sensors, security, gas_ctrl)
                security.tick()
                gas_ctrl.tick()
                poll_stdin_reset(gas_ctrl)
    except KeyboardInterrupt:
        print("\nOprit.")
    except serial.SerialException as exc:
        logging.error("Conexiune seriala: %s", exc)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())