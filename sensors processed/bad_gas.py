"""Monitorizare gaz (MQ-2) si control releu pe Raspberry Pi 4. Necesita pyserial."""
import argparse
import json
import logging
import sys
import time
from dataclasses import dataclass
from enum import Enum
from typing import Optional

import serial

# Ajusteaza pragul in functie de valorile ADC (0-1023) citite in aer curat vs. gaz
GAS_THRESHOLD = 400
SAFE_THRESHOLD = 300
TRIGGER_CONSECUTIVE_READINGS = 3
COOLDOWN_SEC = 15.0
REQUIRE_MANUAL_RESET = True
GAS_ALERT_MESSAGE = "alimentarea cu gaz/curent a fost oprita, aerisire activata"


class GasState(str, Enum):
    NORMAL = "NORMAL"
    GAS_ALERT = "GAS_ALERT"
    COOLDOWN = "COOLDOWN"


@dataclass
class GasConfig:
    gas_threshold: int = GAS_THRESHOLD
    safe_threshold: int = SAFE_THRESHOLD
    trigger_readings: int = TRIGGER_CONSECUTIVE_READINGS
    cooldown_sec: float = COOLDOWN_SEC
    require_manual_reset: bool = REQUIRE_MANUAL_RESET


def notify_gas_alert(message: str, event_data: dict):
    """Notifica la detectia gazului. Inlocuieste aici cu webhook / Telegram / email."""
    logging.critical("[NOTIFY_GAS] %s | data=%s", message, event_data)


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
        if self.sensors.data.relay_on is True:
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
        """Reseteaza alarma dupa verificarea zonei si aerisire."""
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


def poll_stdin_reset(controller: GasRelayController):
    """Permite resetarea manuala tastand 'r' + Enter fara a bloca bucla."""
    try:
        import select
        readable, _, _ = select.select([sys.stdin], [], [], 0.0)
        if readable:
            line = sys.stdin.readline()
            if line and line.strip().lower() == "r":
                controller.manual_reset()
    except (OSError, ValueError):
        pass


def process_event(event, sensors: ArduinoSensors, controller: GasRelayController):
    data = sensors.data
    kind = event["type"]

    if kind == "boot":
        logging.info("Arduino a pornit (ts=%s)", event.get("ts"))
        controller.on_boot()
    elif kind == "gas":
        logging.info("Gaz (ADC): %d", data.gas_raw)
        if data.gas_raw is not None:
            controller.on_gas_reading(data.gas_raw, event)
    elif kind == "relay":
        logging.info("Stare releu confirmata de Arduino: %s", data.relay_on)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", default="/dev/ttyACM0")
    parser.add_argument("--threshold", type=int, default=GAS_THRESHOLD)
    parser.add_argument("--safe-threshold", type=int, default=SAFE_THRESHOLD)
    parser.add_argument("--auto-reset", action="store_true", help="Permite revenirea automata dupa cooldown")
    args = parser.parse_args()

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(message)s",
    )

    config = GasConfig(
        gas_threshold=args.threshold,
        safe_threshold=args.safe_threshold,
        require_manual_reset=not args.auto_reset,
    )

    try:
        with ArduinoSensors(args.port) as sensors:
            controller = GasRelayController(sensors, config)
            logging.info(
                "Conectat la %s | Prag gaz: %d | Prag sigur: %d | Tasta 'r' + Enter pentru reset.",
                args.port,
                config.gas_threshold,
                config.safe_threshold,
            )
            while True:
                event = sensors.read_event()
                if event is not None:
                    process_event(event, sensors, controller)
                controller.tick()
                poll_stdin_reset(controller)
    except KeyboardInterrupt:
        print("\nMonitorizare oprita.")
    except serial.SerialException as exc:
        logging.error("Conexiune seriala: %s", exc)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())