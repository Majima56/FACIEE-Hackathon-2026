"""Arduino Mega-Raspberry Pi interface: PIR/RFID security, gas relay, and webhook.

PIR door/light actions are simulated in software; no actuators are controlled.
Requires pyserial.
"""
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


# ---------------- CONFIGURATION ----------------
AUTHORIZED_UIDS: Set[str] = {"231BB5FA"}
ARM_DELAY_SEC = 30.0
RFID_COOLDOWN_SEC = 1.5

GAS_THRESHOLD = 400
SAFE_THRESHOLD = 300
TRIGGER_CONSECUTIVE_READINGS = 3
COOLDOWN_SEC = 15.0
REQUIRE_MANUAL_RESET = True
GAS_ALERT_MESSAGE = "alimentarea cu gaz/curent a fost oprita, aerisire activata"

WEBHOOK_URL = ""
WEBHOOK_TIMEOUT_SEC = 5.0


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


def send_webhook(alert_type: str, message: str, event_data: dict, webhook_url: str):
    """Send a JSON notification to the configured webhook, if provided."""
    target_url = webhook_url.strip()
    if not target_url:
        logging.warning(
            "[WEBHOOK] WEBHOOK_URL is not set; '%s' notification not sent.",
            alert_type,
        )
        return

    payload = {
        "event": alert_type,
        "message": message,
        "pi_time": time.time(),
        "sensor_event": event_data,
    }
    request = urllib.request.Request(
        url=target_url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )

    try:
        with urllib.request.urlopen(request, timeout=WEBHOOK_TIMEOUT_SEC) as response:
            logging.info("[WEBHOOK] '%s' sent (HTTP %s).", alert_type, response.status)
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        logging.error("[WEBHOOK] Failed to send '%s': %s", alert_type, exc)


def notify_intrusion(message: str, event_data: dict, webhook_url: str):
    logging.critical("[NOTIFY_PIR_ALARM] %s | data=%s", message, event_data)
    send_webhook("pir_intrusion_alarm", message, event_data, webhook_url)


def notify_pir_automation(message: str, event_data: dict, webhook_url: str):
    """Lower-priority notification for simulated PIR automation."""
    logging.info("[NOTIFY_PIR_AUTOMATION] %s | data=%s", message, event_data)
    send_webhook("pir_automation", message, event_data, webhook_url)


def notify_gas_alert(message: str, event_data: dict, webhook_url: str):
    logging.critical("[NOTIFY_GAS] %s | data=%s", message, event_data)
    send_webhook("gas_alert", message, event_data, webhook_url)


class PirRfidSecurityController:
    def __init__(self, config: Optional[SecurityConfig] = None, webhook_url: str = ""):
        self.config = config or SecurityConfig()
        self.webhook_url = webhook_url
        self.state = SecurityState.DISARMED
        self._arm_deadline: Optional[float] = None
        self._alarm_sent = False
        self._last_uid: Optional[str] = None
        self._last_uid_time = 0.0

        # Software-only demo states; these do not represent physical devices.
        self.simulated_door_open = False
        self.simulated_lights_on = False

    def _set_state(self, new_state: SecurityState, reason: str = ""):
        if new_state != self.state:
            old = self.state.value
            self.state = new_state
            suffix = f" ({reason})" if reason else ""
            logging.info("[SECURITY] %s -> %s%s", old, new_state.value, suffix)

    def _start_arming(self, uid: str):
        self._alarm_sent = False
        self._arm_deadline = time.monotonic() + self.config.arm_delay_sec
        self._set_state(
            SecurityState.ARMING,
            f"card {uid}; arming in {self.config.arm_delay_sec:.0f}s",
        )

    def _disarm(self, uid: str):
        self._arm_deadline = None
        self._alarm_sent = False
        self._set_state(SecurityState.DISARMED, f"card {uid}")

    def on_boot(self):
        self._arm_deadline = None
        self._alarm_sent = False
        self._set_state(SecurityState.DISARMED, "Arduino boot")

    def _toggle_demo_outputs(self, event_data: dict):
        """Toggle software-only indicators and report the simulated action."""
        self.simulated_door_open = not self.simulated_door_open
        self.simulated_lights_on = not self.simulated_lights_on

        door = "OPEN" if self.simulated_door_open else "CLOSED"
        lights = "ON" if self.simulated_lights_on else "OFF"

        notify_pir_automation(
            f"PIR detected motion: simulated door would be {door}; "
            f"simulated lights would be {lights}. No hardware was controlled.",
            event_data,
            self.webhook_url,
        )

    def on_motion(self, motion: bool, event_data: dict):
        if not motion:
            return

        if self.state in (SecurityState.DISARMED, SecurityState.ARMING):
            self._toggle_demo_outputs(event_data)
        elif self.state == SecurityState.ARMED:
            self._set_state(SecurityState.ALARM, "PIR motion detected")
            if not self._alarm_sent:
                self._alarm_sent = True
                notify_intrusion(
                    "Security alert: PIR motion detected!",
                    event_data,
                    self.webhook_url,
                )
        elif self.state == SecurityState.ALARM:
            logging.warning("[SECURITY] Additional motion while alarm is active.")

    def on_rfid(self, uid: str):
        normalized_uid = uid.strip().upper()
        now = time.monotonic()

        if (
            normalized_uid == self._last_uid
            and now - self._last_uid_time < self.config.rfid_cooldown_sec
        ):
            return

        self._last_uid = normalized_uid
        self._last_uid_time = now

        if normalized_uid not in self.config.authorized_uids:
            logging.warning(
                "[SECURITY] Unauthorized RFID card: %s (state: %s)",
                normalized_uid,
                self.state.value,
            )
            return

        if self.state == SecurityState.DISARMED:
            self._start_arming(normalized_uid)
        else:
            self._disarm(normalized_uid)

    def tick(self):
        if self.state == SecurityState.ARMING and self._arm_deadline is not None:
            if time.monotonic() >= self._arm_deadline:
                self._arm_deadline = None
                self._set_state(SecurityState.ARMED, "arming delay finished")


class GasRelayController:
    def __init__(
        self,
        sensors: "ArduinoSensors",
        config: Optional[GasConfig] = None,
        webhook_url: str = "",
    ):
        self.sensors = sensors
        self.config = config or GasConfig()
        self.webhook_url = webhook_url
        self.state = GasState.NORMAL
        self._high_count = 0
        self._cooldown_start: Optional[float] = None
        self._alert_sent = False

    def _set_state(self, new_state: GasState, reason: str = ""):
        if new_state != self.state:
            old = self.state.value
            self.state = new_state
            suffix = f" (ADC={reason})" if reason else ""
            logging.info("[GAS_CTRL] %s -> %s%s", old, new_state.value, suffix)

    def _engage_gas_cutoff(self, raw_value: int, event_data: dict):
        self._cooldown_start = None
        self._set_state(GasState.GAS_ALERT, str(raw_value))

        if self.sensors.data.relay_on is not True:
            self.sensors.set_relay(True)

        if not self._alert_sent:
            self._alert_sent = True
            notify_gas_alert(GAS_ALERT_MESSAGE, event_data, self.webhook_url)

    def on_boot(self):
        self._high_count = 0
        self._cooldown_start = None
        self._alert_sent = False
        self._set_state(GasState.NORMAL, "Arduino boot")

        if self.sensors.data.relay_on is not False:
            self.sensors.set_relay(False)

    def on_gas_reading(self, raw_value: int, event_data: dict):
        if self.state == GasState.NORMAL:
            if raw_value >= self.config.gas_threshold:
                self._high_count += 1
                logging.warning(
                    "[GAS] High reading: %d (%d/%d)",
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

            if (
                not self.config.require_manual_reset
                and raw_value <= self.config.safe_threshold
            ):
                self._set_state(GasState.COOLDOWN, str(raw_value))
                self._cooldown_start = time.monotonic()

        elif self.state == GasState.COOLDOWN:
            if raw_value >= self.config.gas_threshold:
                logging.warning("[GAS] Reading rose during cooldown (%d).", raw_value)
                self._engage_gas_cutoff(raw_value, event_data)
            elif raw_value > self.config.safe_threshold:
                self._cooldown_start = time.monotonic()

    def manual_reset(self):
        current_gas = self.sensors.data.gas_raw
        if current_gas is not None and current_gas > self.config.safe_threshold:
            logging.warning(
                "[GAS_CTRL] Reset refused: gas level is still %d (> %d).",
                current_gas,
                self.config.safe_threshold,
            )
            return

        self._high_count = 0
        self._cooldown_start = None
        self._alert_sent = False
        self._set_state(GasState.NORMAL, "manual reset")
        self.sensors.set_relay(False)

    def tick(self):
        if self.state == GasState.COOLDOWN and self._cooldown_start is not None:
            if time.monotonic() - self._cooldown_start >= self.config.cooldown_sec:
                self._cooldown_start = None
                self._alert_sent = False
                self._set_state(GasState.NORMAL, "cooldown finished")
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
        self.connection = serial.Serial(
            port,
            baudrate,
            timeout=0.2,
            write_timeout=1,
        )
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
                raise ValueError("Invalid event format")
            self._update(event)
        except (ValueError, KeyError, TypeError, UnicodeDecodeError) as exc:
            logging.warning("Invalid message: %s", exc)
            return None

        return event

    def _update(self, event):
        kind = event["type"]
        if kind == "boot":
            self.data = SensorData()

        data = self.data
        if kind == "dht":
            if event.get("error"):
                data.temperature = None
                data.humidity = None
                data.dht_error = True
            else:
                data.temperature = float(event["temp"])
                data.humidity = float(event["hum"])
                data.dht_error = False
        elif kind == "gas":
            data.gas_raw = int(event["raw"])
        elif kind == "pir":
            motion = event["motion"]
            if not isinstance(motion, bool):
                raise ValueError("'motion' must be a JSON boolean")
            data.motion = motion
        elif kind == "rfid":
            data.rfid_uid = str(event["uid"]).strip().upper()
        elif kind == "relay":
            relay_on = event["on"]
            if not isinstance(relay_on, bool):
                raise ValueError("'on' must be a JSON boolean")
            data.relay_on = relay_on

        data.arduino_ts = event.get("ts")
        data.received_at = time.time()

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
        logging.info("Arduino booted (ts=%s)", event.get("ts"))
        security.on_boot()
        gas_ctrl.on_boot()
    elif kind == "dht":
        if data.dht_error:
            logging.debug("DHT11: read error")
        else:
            logging.debug(
                "Temperature: %.1f C | Humidity: %.0f%%",
                data.temperature,
                data.humidity,
            )
    elif kind == "gas":
        if data.gas_raw is None:
            logging.warning("Gas event without a raw value.")
        else:
            logging.debug("Gas (ADC): %d", data.gas_raw)
            gas_ctrl.on_gas_reading(data.gas_raw, event)
    elif kind == "pir":
        logging.info("PIR motion: %s", data.motion)
        security.on_motion(data.motion is True, event)
    elif kind == "rfid":
        logging.info("RFID card scanned: %s", data.rfid_uid)
        if data.rfid_uid:
            security.on_rfid(data.rfid_uid)
    elif kind == "relay":
        logging.info("Relay state confirmed by Arduino: %s", data.relay_on)
    else:
        logging.info("Event: %s", event)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", default="/dev/ttyACM0")
    parser.add_argument("--webhook-url", default=WEBHOOK_URL)
    parser.add_argument("--threshold", type=int, default=GAS_THRESHOLD)
    parser.add_argument("--safe-threshold", type=int, default=SAFE_THRESHOLD)
    parser.add_argument(
        "--auto-reset",
        action="store_true",
        help="Automatically clear the gas alarm after the safe-level cooldown",
    )
    args = parser.parse_args()

    if args.threshold <= args.safe_threshold:
        parser.error("--threshold must be greater than --safe-threshold")

    webhook_url = args.webhook_url.strip()

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(message)s",
    )

    security_config = SecurityConfig(
        authorized_uids={uid.strip().upper() for uid in AUTHORIZED_UIDS}
    )
    gas_config = GasConfig(
        gas_threshold=args.threshold,
        safe_threshold=args.safe_threshold,
        require_manual_reset=not args.auto_reset,
    )

    try:
        with ArduinoSensors(args.port) as sensors:
            security = PirRfidSecurityController(security_config, webhook_url)
            gas_ctrl = GasRelayController(sensors, gas_config, webhook_url)

            logging.info(
                "Connected to %s | authorized UIDs: %s | gas threshold: %d | webhook: %s",
                args.port,
                sorted(security_config.authorized_uids),
                gas_config.gas_threshold,
                webhook_url or "NOT CONFIGURED",
            )
            logging.info(
                "[PIR DEMO] Motion while disarmed sends a lower-priority webhook for "
                "simulated door/light toggles; no door or light hardware is controlled."
            )

            while True:
                event = sensors.read_event()
                if event is not None:
                    process_event(event, sensors, security, gas_ctrl)

                security.tick()
                gas_ctrl.tick()
                poll_stdin_reset(gas_ctrl)

    except KeyboardInterrupt:
        print("\nStopped.")
    except serial.SerialException as exc:
        logging.error("Serial connection error: %s", exc)
        return 1

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
